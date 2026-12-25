// Lane 2 Realm Pack: Crown & Spine Spine-Axis Gods
// (Genie, Zeus, Prometheus, Poseidon, Hephaestus, Sun Wukong).
//
// Follows the 4-layer synthesis formula (OS function + 180-degree perimeter shell +
// cultural trim/workstation + dual-theme arcaneOnly / steampunkOnly props) while strictly
// honoring slab corridor clearance (r <= 2.30 inner sanctuary, r >= 6.45 outer flanks, z <= 0.6)
// and zero-light / tracked-geometry budgets.
import {createGodRealmRoom} from '../formula.js'

const TAU = Math.PI * 2

function clamp(v, lo, hi) {
  return Math.min(hi, Math.max(lo, v))
}

function lerp(a, b, t) {
  return a + (b - a) * t
}

function readInteraction(state) {
  const ix = state?.interaction
  return {
    mode: ix?.state ?? 'IDLE',
    phase: Number.isFinite(ix?.phase) ? ix.phase : 0,
    focusWeight: Number.isFinite(ix?.focusWeight) ? clamp(ix.focusWeight, 0, 1) : 0,
    workIntensity: Number.isFinite(ix?.workIntensity) ? clamp(ix.workIntensity, 0, 1) : 0,
    handoffPulse: Number.isFinite(ix?.handoffPulse) ? clamp(ix.handoffPulse, 0, 1) : 0,
  }
}

/**
 * Null-honest GPU VRAM ratio reader for Sun Wukong's extensible Ruyi Jingu Bang.
 * Returns null unless both vram_used_gb and vram_total_gb are finite and valid.
 */
function readRealVramRatio(state) {
  const gpu = state?.telemetry?.gpu
  const used = gpu?.vram_used_gb
  const total = gpu?.vram_total_gb
  if (!Number.isFinite(used) || !Number.isFinite(total) || total <= 0 || used < 0) return null
  return clamp(used / total, 0, 1)
}

// ============================================================================
// 1. GENIE — Crown Aperture Sanctum (hive_ai / Arabian Geometric)
//    Primary: Brass/crystal girih star-tile routing dais & crown gimbal
//    Secondary: Floating brass astrolabe lanterns
// ============================================================================
const GENIE_RECIPE = Object.freeze({
  id: 'genie',
  zoneId: 'hive_ai',
  inlayStyle: 'girih',
  shellStyle: 'crown_dais',
  entranceId: 'crown_aperture',
  entranceSide: -1,
  buildProps(_THREE, k, {accentMat}) {
    const primary = k.group(undefined, 'genie-girih-dais')
    primary.position.set(1.14, 0, -1.26)
    primary.rotation.y = -0.26

    // Tiered octagonal-feel stone & brass routing dais (max radius <= 0.48)
    k.cyl(k.mats.stone, 0.44, 0.48, 0.16, 8, [0, 0.08, 0], primary)
    k.cyl(k.mats.brass, 0.40, 0.43, 0.12, 8, [0, 0.22, 0], primary)
    k.torus(k.mats.gold, 0.41, 0.025, 16, [0, 0.28, 0], primary, [Math.PI / 2, 0, 0])

    // Rotating 8-point girih star-tile routing deck
    const starDeck = k.group(primary, 'genie-star-deck')
    starDeck.position.set(0, 0.34, 0)
    k.box(k.mats.brass, [0.52, 0.04, 0.52], [0, 0, 0], starDeck)
    k.box(k.mats.gold, [0.52, 0.042, 0.52], [0, 0.004, 0], starDeck, [0, Math.PI / 4, 0])
    k.cyl(k.mats.stone, 0.22, 0.24, 0.06, 8, [0, 0.03, 0], starDeck)

    const routeNodes = []
    for (let i = 0; i < 8; i++) {
      const a = (i / 8) * TAU
      const node = k.oct(accentMat, 0.045, [Math.cos(a) * 0.33, 0.06, Math.sin(a) * 0.33], starDeck, [0.9, 1.25, 0.9])
      routeNodes.push(node)
    }

    // Central crown aperture gimbal & routing core (tilts on USER_FOCUS)
    const gimbal = k.group(primary, 'genie-crown-gimbal')
    gimbal.position.set(0, 1.16, 0)
    const outerRing = k.torus(k.mats.brass, 0.34, 0.024, 18, [0, 0, 0], gimbal)
    const innerRing = k.torus(k.mats.gold, 0.24, 0.018, 16, [0, 0, 0], gimbal, [0, Math.PI / 2, 0])
    const coreAnchor = k.group(gimbal, 'genie-core-anchor')

    // Arcane-only floating crystal star-prism, iris petals & crescent finials
    const agPrim = k.arcaneOnly(primary)
    k.torus(k.mats.glowCrown, 0.28, 0.016, 16, [0, 0.62, 0], agPrim, [Math.PI / 2, 0, 0])
    const agGimbal = k.arcaneOnly(coreAnchor)
    const arcanePrism = k.oct(k.mats.crystal, 0.13, [0, 0, 0], agGimbal, [0.85, 1.45, 0.85])
    const irisPetals = []
    for (let i = 0; i < 6; i++) {
      const a = (i / 6) * TAU
      const p = k.oct(k.mats.glowCrown, 0.048, [Math.cos(a) * 0.22, Math.sin(a) * 0.22, 0], agGimbal, [0.65, 1.3, 0.4], [0, 0, a])
      irisPetals.push({mesh: p, angle: a})
    }

    // Steampunk-only geared escapement collar, pointer needles & amber aperture lens
    const sgPrim = k.steampunkOnly(primary)
    k.cyl(k.mats.iron, 0.12, 0.16, 0.52, 8, [0, 0.60, 0], sgPrim)
    k.torus(k.mats.brass, 0.18, 0.024, 12, [0, 0.72, 0], sgPrim, [Math.PI / 2, 0, 0])
    const sgGimbal = k.steampunkOnly(coreAnchor)
    const steamLens = k.sphere(k.mats.glowCrown, 0.105, 10, [0, 0, 0], sgGimbal)
    const pointerA = k.box(k.mats.gold, [0.34, 0.022, 0.022], [0, 0, 0.04], sgGimbal)
    const pointerB = k.box(k.mats.brass, [0.022, 0.34, 0.022], [0, 0, -0.04], sgGimbal)

    // Secondary flank props: Floating brass astrolabe lanterns (r >= 6.85, z <= -0.95)
    const flankSpecs = [
      {pos: [-7.05, 0, -0.85], rotY: 0.32, baseY: 1.72, phase: 0},
      {pos: [7.05, 0, -0.85], rotY: -0.32, baseY: 1.80, phase: 2.1},
      {pos: [7.05, 0, -3.30], rotY: -0.62, baseY: 1.66, phase: 4.2},
    ]
    const lanterns = []
    for (let i = 0; i < flankSpecs.length; i++) {
      const spec = flankSpecs[i]
      const flank = k.group(undefined, `genie-astrolabe-lantern-${i}`)
      flank.position.set(spec.pos[0], spec.pos[1], spec.pos[2])
      flank.rotation.y = spec.rotY

      // Lotus plinth base
      k.cyl(k.mats.stone, 0.32, 0.38, 0.24, 8, [0, 0.12, 0], flank)
      k.torus(k.mats.gold, 0.31, 0.025, 14, [0, 0.25, 0], flank, [Math.PI / 2, 0, 0])

      // Arcane: pure levitation halo on plinth; Steampunk: brass davit stanchion
      const agFlank = k.arcaneOnly(flank)
      k.torus(k.mats.glowCrown, 0.22, 0.02, 14, [0, 0.34, 0], agFlank, [Math.PI / 2, 0, 0])

      const sgFlank = k.steampunkOnly(flank)
      k.cyl(k.mats.iron, 0.045, 0.06, 2.28, 8, [0, 1.38, -0.26], sgFlank)
      k.arch(k.mats.brass, 0.26, 0.032, 12, [0, 2.38, -0.02], sgFlank, [0, Math.PI / 2, 0])
      k.cyl(k.mats.brass, 0.018, 0.018, 0.34, 6, [0, 2.34, 0], sgFlank)

      // Floating astrolabe lantern body
      const body = k.group(flank, `genie-lantern-body-${i}`)
      body.position.set(0, spec.baseY, 0)
      const meridianA = k.torus(k.mats.brass, 0.28, 0.022, 16, [0, 0, 0], body)
      const meridianB = k.torus(k.mats.gold, 0.23, 0.018, 14, [0, 0, 0], body, [0, Math.PI / 2, 0])
      k.cone(k.mats.gold, 0.16, 0.20, 6, [0, 0.24, 0], body)
      k.cone(k.mats.brass, 0.14, 0.18, 6, [0, -0.22, 0], body, [Math.PI, 0, 0])
      const lanternGlow = k.sphere(k.mats.glowCrown, 0.12, 10, [0, 0, 0], body)

      const agPod = k.arcaneOnly(body)
      k.oct(k.mats.crystal, 0.11, [0, -0.38, 0], agPod, [0.7, 1.3, 0.7])

      const sgPod = k.steampunkOnly(body)
      k.cyl(k.mats.glass, 0.15, 0.15, 0.24, 8, [0, 0, 0], sgPod)
      k.torus(k.mats.iron, 0.16, 0.018, 12, [0, 0.12, 0], sgPod, [Math.PI / 2, 0, 0])

      lanterns.push({body, meridianA, meridianB, lanternGlow, baseY: spec.baseY, phase: spec.phase})
    }

    let triggerPulse = 0

    return {
      trigger() {
        triggerPulse = 1.0
      },
      update(dt, time, state = {}) {
        if (state.frozen) return
        const safeDt = Number.isFinite(dt) && dt > 0 ? Math.min(0.2, dt) : 0
        triggerPulse = Math.max(0, triggerPulse - safeDt * 0.9)

        const ix = readInteraction(state)
        const pulse = Math.max(ix.handoffPulse, triggerPulse)
        const activeBoost = ix.mode === 'TELEMETRY_ACTIVE' ? 1 : ix.mode === 'HANDOFF' ? 1.35 : 0
        const focusBoost = ix.mode === 'USER_FOCUS' ? 1 : ix.focusWeight

        // Star-tile routing deck spins steadily in IDLE, speeds up in TELEMETRY_ACTIVE / HANDOFF
        starDeck.rotation.y += safeDt * (0.35 + ix.workIntensity * 1.35 + pulse * 1.4)
        for (let i = 0; i < routeNodes.length; i++) {
          const wave = 0.5 + 0.5 * Math.sin(time * (1.8 + activeBoost * 3.8) - i * (TAU / 8))
          const s = 0.85 + wave * (0.18 + activeBoost * 0.42) + pulse * 0.35
          routeNodes[i].scale.set(0.9 * s, 1.25 * s, 0.9 * s)
        }

        // Crown gimbal tilts smoothly toward visitor on USER_FOCUS, precesses otherwise
        gimbal.rotation.x = lerp(gimbal.rotation.x, focusBoost * 0.42, Math.min(1, safeDt * 6 + 0.08))
        gimbal.position.y = 1.16 + Math.sin(time * 1.4) * 0.04 + focusBoost * 0.12 + pulse * 0.14
        outerRing.rotation.y += safeDt * (0.45 + ix.workIntensity * 1.2 + pulse * 1.6)
        innerRing.rotation.x += safeDt * (0.6 + ix.workIntensity * 1.6)

        arcanePrism.rotation.y -= safeDt * (0.9 + ix.workIntensity * 2.0)
        const prismScale = 1 + Math.sin(time * 2.4) * 0.07 + pulse * 0.28
        arcanePrism.scale.set(0.85 * prismScale, 1.45 * prismScale, 0.85 * prismScale)
        steamLens.scale.setScalar(1 + Math.sin(time * 2.4) * 0.06 + pulse * 0.24)
        pointerA.rotation.z += safeDt * (0.8 + ix.workIntensity * 2.6 + pulse * 2.2)
        pointerB.rotation.z -= safeDt * (0.55 + ix.workIntensity * 1.9)

        // Iris petals expand on HANDOFF / trigger (clamped strictly <= 0.31 local radius)
        const irisR = 0.21 + pulse * 0.09 + activeBoost * 0.03
        for (const p of irisPetals) {
          const a = p.angle + time * (0.4 + activeBoost * 0.8)
          p.mesh.position.set(Math.cos(a) * irisR, Math.sin(a) * irisR, 0)
          p.mesh.rotation.z = a
        }

        // Astrolabe lanterns bob & track
        for (const l of lanterns) {
          l.body.position.y = l.baseY + Math.sin(time * (1.2 + activeBoost * 0.8) + l.phase) * 0.09 + pulse * 0.18
          l.meridianA.rotation.y += safeDt * (0.4 + ix.workIntensity * 1.1 + pulse * 1.4)
          l.meridianB.rotation.x += safeDt * (0.3 + ix.workIntensity * 0.9)
          l.lanternGlow.scale.setScalar(1 + Math.sin(time * 2.0 + l.phase) * 0.08 + pulse * 0.25)
        }
      },
    }
  },
})

// ============================================================================
// 2. ZEUS — Olympian Command Dais (hive_ai / Ancient Greek)
//    Primary: Doric conduit pillar & keraunos ring
//    Secondary: Storm-brass thunder standards
// ============================================================================
const ZEUS_RECIPE = Object.freeze({
  id: 'zeus',
  zoneId: 'hive_ai',
  inlayStyle: 'girih',
  shellStyle: 'crown_dais',
  entranceId: 'crown_aperture',
  entranceSide: 1,
  buildProps(_THREE, k, {accentMat}) {
    const primary = k.group(undefined, 'zeus-doric-conduit')
    primary.position.set(-1.14, 0, -1.26)
    primary.rotation.y = 0.26

    // Stepped Greek Doric stylobate & fluted stone column (half-extent <= 0.48)
    k.box(k.mats.stone, [0.76, 0.14, 0.76], [0, 0.07, 0], primary)
    k.box(k.mats.stone, [0.62, 0.12, 0.62], [0, 0.20, 0], primary)
    k.cyl(k.mats.stone, 0.19, 0.23, 1.32, 12, [0, 0.92, 0], primary)
    k.cyl(k.mats.stone, 0.30, 0.20, 0.14, 12, [0, 1.65, 0], primary)
    k.box(k.mats.gold, [0.60, 0.09, 0.60], [0, 1.76, 0], primary)

    // Keraunos thunderbolt ring assembly above the capital
    const keraunos = k.group(primary, 'zeus-keraunos-ring')
    keraunos.position.set(0, 2.24, 0)
    const ring = k.torus(k.mats.gold, 0.34, 0.03, 18, [0, 0, 0], keraunos)
    const stormCore = k.oct(accentMat, 0.13, [0, 0, 0], keraunos, [0.95, 1.35, 0.95])
    const tines = []
    for (let i = 0; i < 4; i++) {
      const a = (i / 4) * TAU + Math.PI / 4
      const tine = k.cone(k.mats.gold, 0.045, 0.22, 5, [Math.cos(a) * 0.27, Math.sin(a) * 0.27, 0], keraunos, [0, 0, a - Math.PI / 2])
      tines.push(tine)
    }

    // Arcane-only floating sky-crystal lightning shards & corona
    const agPrim = k.arcaneOnly(primary)
    const agCorona = k.torus(k.mats.glowCool, 0.34, 0.018, 16, [0, 1.84, 0], agPrim, [Math.PI / 2, 0, 0])
    const agShards = []
    for (let i = 0; i < 4; i++) {
      const a = (i / 4) * TAU
      const s = k.oct(k.mats.crystal, 0.06, [Math.cos(a) * 0.31, 1.15 + (i % 2) * 0.25, Math.sin(a) * 0.31], agPrim, [0.6, 1.6, 0.6])
      agShards.push({mesh: s, angle: a, baseY: 1.15 + (i % 2) * 0.25})
    }

    // Steampunk-only copper/brass Tesla coil windings & spark-gap horns
    const sgPrim = k.steampunkOnly(primary)
    for (let i = 0; i < 4; i++) {
      k.torus(k.mats.brass, 0.26, 0.024, 14, [0, 0.56 + i * 0.26, 0], sgPrim, [Math.PI / 2, 0, 0])
    }
    for (const side of [-1, 1]) {
      k.cyl(k.mats.iron, 0.03, 0.04, 1.24, 6, [side * 0.27, 0.96, 0], sgPrim)
      k.cone(k.mats.brass, 0.045, 0.26, 6, [side * 0.24, 1.94, 0], sgPrim, [0, 0, -side * 0.22])
      k.sphere(k.mats.glowCrown, 0.048, 8, [side * 0.27, 2.08, 0], sgPrim)
    }

    // Secondary flank props: Storm-brass thunder standards (r >= 6.85, z <= -0.95)
    // Entrance is on +1 side (+7.25, 0, -5.6), so rear extra standard goes on -1 side
    const flankSpecs = [
      {pos: [-7.05, 0, -0.85], rotY: 0.34, phase: 0},
      {pos: [7.05, 0, -0.85], rotY: -0.34, phase: 2.0},
      {pos: [-7.05, 0, -3.30], rotY: 0.64, phase: 4.0},
    ]
    const standards = []
    for (let i = 0; i < flankSpecs.length; i++) {
      const spec = flankSpecs[i]
      const st = k.group(undefined, `zeus-thunder-standard-${i}`)
      st.position.set(spec.pos[0], spec.pos[1], spec.pos[2])
      st.rotation.y = spec.rotY

      k.cyl(k.mats.stone, 0.36, 0.42, 0.28, 8, [0, 0.14, 0], st)
      k.cyl(k.mats.brass, 0.055, 0.075, 2.24, 8, [0, 1.38, 0], st)
      k.box(k.mats.gold, [0.68, 0.07, 0.07], [0, 2.18, 0], st)
      k.box(k.mats.gold, [0.16, 0.42, 0.04], [-0.26, 1.94, 0], st, [0, 0, 0.18])
      k.box(k.mats.gold, [0.16, 0.42, 0.04], [0.26, 1.94, 0], st, [0, 0, -0.18])
      const topRing = k.torus(k.mats.brass, 0.22, 0.025, 14, [0, 2.52, 0], st)
      const orb = k.oct(accentMat, 0.11, [0, 2.52, 0], st, [0.85, 1.3, 0.85])

      const agSt = k.arcaneOnly(st)
      k.oct(k.mats.crystal, 0.07, [-0.34, 2.28, 0], agSt)
      k.oct(k.mats.crystal, 0.07, [0.34, 2.28, 0], agSt)

      const sgSt = k.steampunkOnly(st)
      for (let j = 0; j < 3; j++) {
        k.cyl(k.mats.iron, 0.14, 0.14, 0.05, 8, [0, 0.72 + j * 0.22, 0], sgSt)
      }
      k.cone(k.mats.brass, 0.06, 0.28, 6, [0, 2.86, 0], sgSt)

      standards.push({topRing, orb, phase: spec.phase})
    }

    let triggerPulse = 0

    return {
      trigger() {
        triggerPulse = 1.0
      },
      update(dt, time, state = {}) {
        if (state.frozen) return
        const safeDt = Number.isFinite(dt) && dt > 0 ? Math.min(0.2, dt) : 0
        triggerPulse = Math.max(0, triggerPulse - safeDt * 0.95)

        const ix = readInteraction(state)
        const pulse = Math.max(ix.handoffPulse, triggerPulse)
        const charge = ix.mode === 'TELEMETRY_ACTIVE' ? 1 : ix.mode === 'HANDOFF' ? 1.4 : ix.workIntensity

        keraunos.rotation.x = lerp(keraunos.rotation.x, ix.focusWeight * 0.45, Math.min(1, safeDt * 6 + 0.08))
        keraunos.position.y = 2.24 + Math.sin(time * 1.6) * 0.04 + ix.focusWeight * 0.1 + pulse * 0.16
        ring.rotation.z += safeDt * (0.45 + charge * 2.1 + pulse * 2.4)
        stormCore.rotation.y += safeDt * (1.0 + charge * 2.8)
        const cs = 1 + Math.sin(time * (2.6 + charge * 4.5)) * (0.08 + charge * 0.12) + pulse * 0.35
        stormCore.scale.set(0.95 * cs, 1.35 * cs, 0.95 * cs)

        for (let i = 0; i < tines.length; i++) {
          const ts = 1 + Math.sin(time * (4.0 + charge * 6.0) + i * 1.57) * (0.06 + charge * 0.18) + pulse * 0.28
          tines[i].scale.set(1, ts, 1)
        }

        agCorona.rotation.z -= safeDt * (0.6 + charge * 1.4)
        for (const s of agShards) {
          const a = s.angle + time * (0.55 + charge * 1.1)
          s.mesh.position.set(Math.cos(a) * 0.31, s.baseY + Math.sin(time * 2.2 + s.angle) * 0.06, Math.sin(a) * 0.31)
          s.mesh.rotation.y = a
        }

        for (const st of standards) {
          st.topRing.rotation.y += safeDt * (0.35 + charge * 1.2 + pulse * 1.6)
          const os = 1 + Math.sin(time * (2.2 + charge * 3.6) + st.phase) * 0.1 + pulse * 0.32
          st.orb.scale.set(0.85 * os, 1.3 * os, 0.85 * os)
        }
      },
    }
  },
})

// ============================================================================
// 3. PROMETHEUS — Eternal Brazier Terrace (hive_ai / Ancient Greek)
//    Primary: Eternal bronze ember brazier
//    Secondary: Titan prompt-scroll racks
// ============================================================================
const PROMETHEUS_RECIPE = Object.freeze({
  id: 'prometheus',
  zoneId: 'hive_ai',
  inlayStyle: 'foundry',
  shellStyle: 'crown_dais',
  entranceId: 'crown_aperture',
  entranceSide: -1,
  buildProps(_THREE, k) {
    const primary = k.group(undefined, 'prometheus-brazier')
    primary.position.set(1.14, 0, -1.26)
    primary.rotation.y = -0.26

    // Circular stone hearth plinth & bronze Greek tripod legs (max radius <= 0.46)
    k.cyl(k.mats.stone, 0.43, 0.46, 0.14, 12, [0, 0.07, 0], primary)
    for (let i = 0; i < 3; i++) {
      const a = (i / 3) * TAU
      const lx = Math.cos(a) * 0.25
      const lz = Math.sin(a) * 0.25
      k.cyl(k.mats.brass, 0.036, 0.052, 0.82, 8, [lx, 0.52, lz], primary, [Math.sin(a) * 0.14, 0, -Math.cos(a) * 0.14])
    }
    k.torus(k.mats.gold, 0.24, 0.024, 14, [0, 0.44, 0], primary, [Math.PI / 2, 0, 0])

    // Flared bronze fire-bowl & glowing lava ember bed
    k.cyl(k.mats.brass, 0.42, 0.21, 0.30, 14, [0, 0.94, 0], primary)
    k.torus(k.mats.gold, 0.41, 0.032, 16, [0, 1.09, 0], primary, [Math.PI / 2, 0, 0])
    k.cyl(k.mats.lava, 0.35, 0.32, 0.08, 12, [0, 1.07, 0], primary)

    // Animated multi-tongue Eternal Flame + rising ember motes
    const flameGroup = k.group(primary, 'prometheus-eternal-flame')
    flameGroup.position.set(0, 1.12, 0)
    const mainFlame = k.cone(k.mats.glowForge, 0.20, 0.56, 8, [0, 0.28, 0], flameGroup)
    const crownEmber = k.oct(k.mats.glowWarm, 0.12, [0, 0.48, 0], flameGroup, [0.85, 1.35, 0.85])
    const sideTongues = []
    for (let i = 0; i < 3; i++) {
      const a = (i / 3) * TAU
      const tongue = k.oct(i % 2 ? k.mats.lava : k.mats.glowWarm, 0.095, [Math.cos(a) * 0.12, 0.22, Math.sin(a) * 0.12], flameGroup, [0.7, 1.5, 0.7])
      sideTongues.push({mesh: tongue, angle: a})
    }
    const embers = []
    for (let i = 0; i < 4; i++) {
      const a = (i / 4) * TAU
      const m = k.oct(k.mats.glowForge, 0.032, [Math.cos(a) * 0.16, 0.35 + i * 0.16, Math.sin(a) * 0.16], flameGroup)
      embers.push({mesh: m, angle: a, offset: i * 0.25})
    }

    // Arcane-only floating golden fire-rune halo
    const agPrim = k.arcaneOnly(primary)
    const agHalo = k.group(agPrim, 'prometheus-arcane-halo')
    agHalo.position.set(0, 1.44, 0)
    k.torus(k.mats.gold, 0.38, 0.018, 16, [0, 0, 0], agHalo, [Math.PI / 2, 0, 0])
    for (let i = 0; i < 4; i++) {
      const a = (i / 4) * TAU
      k.oct(k.mats.crystal, 0.052, [Math.cos(a) * 0.38, 0.04, Math.sin(a) * 0.38], agHalo)
    }

    // Steampunk-only gas-regulator pipes & caged iron spark-arrestor hood ring
    const sgPrim = k.steampunkOnly(primary)
    k.cyl(k.mats.iron, 0.09, 0.11, 0.64, 8, [0, 0.44, 0], sgPrim)
    k.cyl(k.mats.brass, 0.07, 0.07, 0.06, 10, [0, 0.42, 0.12], sgPrim, [Math.PI / 2, 0, 0])
    k.torus(k.mats.iron, 0.36, 0.026, 14, [0, 1.76, 0], sgPrim, [Math.PI / 2, 0, 0])
    for (let i = 0; i < 3; i++) {
      const a = (i / 3) * TAU + Math.PI / 3
      k.cyl(k.mats.brass, 0.018, 0.018, 0.68, 6, [Math.cos(a) * 0.36, 1.42, Math.sin(a) * 0.36], sgPrim)
    }

    // Secondary flank props: Titan prompt-scroll racks (r >= 6.85, z <= -0.95)
    const flankSpecs = [
      {pos: [-7.05, 0, -0.85], rotY: 0.36, phase: 0},
      {pos: [7.05, 0, -0.85], rotY: -0.36, phase: 1.9},
      {pos: [7.05, 0, -3.30], rotY: -0.64, phase: 3.8},
    ]
    const sconces = []
    for (let i = 0; i < flankSpecs.length; i++) {
      const spec = flankSpecs[i]
      const rack = k.group(undefined, `prometheus-scroll-rack-${i}`)
      rack.position.set(spec.pos[0], spec.pos[1], spec.pos[2])
      rack.rotation.y = spec.rotY

      // Classical wood & brass scroll rack frame (width 0.88, depth 0.38)
      k.box(k.mats.stone, [0.94, 0.18, 0.44], [0, 0.09, 0], rack)
      k.box(k.mats.wood, [0.10, 1.96, 0.36], [-0.40, 1.16, 0], rack)
      k.box(k.mats.wood, [0.10, 1.96, 0.36], [0.40, 1.16, 0], rack)
      for (let shelf = 0; shelf < 3; shelf++) {
        const sy = 0.54 + shelf * 0.52
        k.box(k.mats.wood, [0.84, 0.06, 0.34], [0, sy, 0], rack)
        // Rolled parchment prompt scrolls on each shelf
        for (const sx of [-0.20, 0.0, 0.20]) {
          k.cyl(k.mats.parchment, 0.052, 0.052, 0.30, 8, [sx, sy + 0.085, 0.02], rack, [Math.PI / 2, 0, 0])
          k.cyl(k.mats.gold, 0.022, 0.022, 0.36, 6, [sx, sy + 0.085, 0.02], rack, [Math.PI / 2, 0, 0])
        }
      }
      k.box(k.mats.brass, [0.96, 0.10, 0.42], [0, 2.18, 0], rack)

      // Top bronze ember sconce
      k.cyl(k.mats.brass, 0.16, 0.09, 0.14, 10, [0, 2.30, 0], rack)
      const sconceFlame = k.oct(k.mats.glowWarm, 0.095, [0, 2.46, 0], rack, [0.8, 1.35, 0.8])
      sconces.push({mesh: sconceFlame, phase: spec.phase})

      const agRack = k.arcaneOnly(rack)
      k.oct(k.mats.crystal, 0.065, [-0.46, 1.65, 0.12], agRack)
      k.oct(k.mats.crystal, 0.065, [0.46, 1.65, 0.12], agRack)

      const sgRack = k.steampunkOnly(rack)
      k.cyl(k.mats.brass, 0.045, 0.045, 1.85, 8, [0.50, 1.12, 0], sgRack)
      k.torus(k.mats.iron, 0.12, 0.022, 10, [-0.50, 1.18, 0], sgRack, [0, Math.PI / 2, 0])
    }

    let triggerPulse = 0

    return {
      trigger() {
        triggerPulse = 1.0
      },
      update(dt, time, state = {}) {
        if (state.frozen) return
        const safeDt = Number.isFinite(dt) && dt > 0 ? Math.min(0.2, dt) : 0
        triggerPulse = Math.max(0, triggerPulse - safeDt * 0.9)

        const ix = readInteraction(state)
        const pulse = Math.max(ix.handoffPulse, triggerPulse)
        const flare = ix.mode === 'TELEMETRY_ACTIVE' ? 1 : ix.mode === 'HANDOFF' ? 1.3 : ix.workIntensity

        // Living eternal flame flicker & telemetry flare
        const fY = 1.0 + Math.sin(time * 5.2) * 0.08 + flare * 0.34 + pulse * 0.45
        const fXZ = 1.0 + Math.cos(time * 4.1) * 0.06 + flare * 0.12
        mainFlame.scale.set(fXZ, fY, fXZ)
        mainFlame.rotation.y += safeDt * (1.2 + flare * 2.2)

        // Crown ember lifts toward visitor on USER_FOCUS or leaps on HANDOFF
        crownEmber.position.set(0, 0.48 + ix.focusWeight * 0.18 + pulse * 0.30, ix.focusWeight * 0.12)
        crownEmber.rotation.y -= safeDt * (1.4 + flare * 2.0)
        const ceScale = 1 + Math.sin(time * 3.4) * 0.09 + pulse * 0.32
        crownEmber.scale.set(0.85 * ceScale, 1.35 * ceScale, 0.85 * ceScale)

        for (let i = 0; i < sideTongues.length; i++) {
          const st = sideTongues[i]
          const a = st.angle + time * (0.9 + flare * 1.6)
          const r = 0.11 + flare * 0.03
          st.mesh.position.set(Math.cos(a) * r, 0.22 + Math.sin(time * 4.8 + i * 2.1) * 0.05, Math.sin(a) * r)
          st.mesh.scale.y = 1.45 + Math.sin(time * 6.0 + i) * 0.22 + flare * 0.35
        }

        for (const e of embers) {
          const cycle = (time * (0.45 + flare * 0.65) + e.offset) % 1
          const a = e.angle + cycle * 1.8
          const r = 0.16 * (1 - cycle * 0.45)
          e.mesh.position.set(Math.cos(a) * r, 0.20 + cycle * 0.78, Math.sin(a) * r)
          e.mesh.scale.setScalar((1 - cycle * 0.65) * (1 + pulse * 0.4))
        }

        agHalo.rotation.y += safeDt * (0.5 + flare * 1.2 + pulse * 1.5)
        agHalo.scale.setScalar(1 + pulse * 0.12)

        for (const s of sconces) {
          const ss = 1 + Math.sin(time * 3.8 + s.phase) * 0.12 + flare * 0.18 + pulse * 0.3
          s.mesh.scale.set(0.8 * ss, 1.35 * ss, 0.8 * ss)
        }
      },
    }
  },
})

// ============================================================================
// 4. POSEIDON — Tide-Lock Shaft (file_system / Aegean Maritime)
//    Primary: Trident-spoked bulkhead wheel
//    Secondary: Aquatic pneumatic filing tubes
// ============================================================================
const POSEIDON_RECIPE = Object.freeze({
  id: 'poseidon',
  zoneId: 'file_system',
  inlayStyle: 'waves',
  shellStyle: 'cutaway_shaft',
  entranceId: 'tide_lock_shaft',
  entranceSide: -1,
  buildProps(_THREE, k) {
    const primary = k.group(undefined, 'poseidon-bulkhead')
    primary.position.set(1.14, 0, -1.26)
    primary.rotation.y = -0.26

    // Maritime bulkhead console housing & viewport (max half-extent <= 0.48)
    k.box(k.mats.stone, [0.84, 0.84, 0.42], [0, 0.42, 0], primary)
    k.box(k.mats.brass, [0.88, 0.08, 0.46], [0, 0.86, 0], primary)
    k.torus(k.mats.brass, 0.40, 0.06, 18, [0, 1.28, -0.02], primary)
    k.cyl(k.mats.water, 0.36, 0.36, 0.07, 16, [0, 1.28, -0.05], primary, [Math.PI / 2, 0, 0])
    k.cyl(k.mats.glass, 0.36, 0.36, 0.09, 16, [0, 1.28, -0.01], primary, [Math.PI / 2, 0, 0])

    // Trident-spoked bulkhead wheel mounted on front face (world z = -1.60)
    const wheel = k.group(primary, 'poseidon-trident-wheel')
    wheel.position.set(0, 1.28, 0.13)
    k.torus(k.mats.gold, 0.31, 0.028, 18, [0, 0, 0], wheel)
    k.cyl(k.mats.brass, 0.072, 0.072, 0.09, 10, [0, 0, 0], wheel, [Math.PI / 2, 0, 0])
    for (let i = 0; i < 3; i++) {
      const a = (i / 3) * TAU
      const spoke = k.group(wheel, `trident-spoke-${i}`)
      spoke.rotation.z = a
      // Main trident shaft + crossbar + 3 prongs
      k.box(k.mats.gold, [0.032, 0.30, 0.03], [0, 0.15, 0], spoke)
      k.box(k.mats.gold, [0.14, 0.026, 0.028], [0, 0.25, 0], spoke)
      k.cone(k.mats.gold, 0.022, 0.11, 5, [0, 0.34, 0], spoke)
      k.cone(k.mats.gold, 0.018, 0.085, 5, [-0.058, 0.30, 0], spoke)
      k.cone(k.mats.gold, 0.018, 0.085, 5, [0.058, 0.30, 0], spoke)
      // Counter grip peg at +60 deg
      const peg = k.group(wheel)
      peg.rotation.z = a + Math.PI / 3
      k.cyl(k.mats.brass, 0.02, 0.024, 0.34, 6, [0, 0.17, 0], peg)
    }

    // Arcane-only sculpted hydro-crystal wave fins & floating aqua core orbs
    const agPrim = k.arcaneOnly(primary)
    const hydroCore = k.oct(k.mats.glowCool, 0.09, [0, 1.28, 0.04], agPrim)
    for (const side of [-1, 1]) {
      k.oct(k.mats.water, 0.11, [side * 0.44, 1.18, -0.02], agPrim, [0.55, 1.65, 0.65], [0, 0, -side * 0.32])
      k.oct(k.mats.crystal, 0.075, [side * 0.36, 1.64, -0.02], agPrim, [0.6, 1.3, 0.6], [0, 0, -side * 0.55])
    }

    // Steampunk-only riveted iron manifold, twin pressure valves & equalizer pipe
    const sgPrim = k.steampunkOnly(primary)
    k.arch(k.mats.brass, 0.44, 0.032, 14, [0, 1.32, -0.10], sgPrim)
    for (const side of [-1, 1]) {
      k.cyl(k.mats.iron, 0.06, 0.06, 0.78, 8, [side * 0.40, 0.44, 0.10], sgPrim)
      k.torus(k.mats.gold, 0.075, 0.016, 10, [side * 0.40, 0.62, 0.18], sgPrim)
    }

    // Secondary flank props: Aquatic pneumatic filing tubes (r >= 6.85, z <= -0.95)
    const flankSpecs = [
      {pos: [-7.05, 0, -0.85], rotY: 0.34, phase: 0},
      {pos: [7.05, 0, -0.85], rotY: -0.34, phase: 2.1},
      {pos: [7.05, 0, -3.25], rotY: -0.62, phase: 4.2},
    ]
    const capsules = []
    for (let i = 0; i < flankSpecs.length; i++) {
      const spec = flankSpecs[i]
      const bank = k.group(undefined, `poseidon-pneumatic-bank-${i}`)
      bank.position.set(spec.pos[0], spec.pos[1], spec.pos[2])
      bank.rotation.y = spec.rotY

      // Maritime manifold dock & crown collector
      k.cyl(k.mats.stone, 0.38, 0.44, 0.28, 10, [0, 0.14, 0], bank)
      k.cyl(k.mats.brass, 0.36, 0.38, 0.10, 10, [0, 0.32, 0], bank)
      k.cyl(k.mats.brass, 0.36, 0.36, 0.14, 10, [0, 2.58, 0], bank)
      k.torus(k.mats.gold, 0.35, 0.025, 14, [0, 2.66, 0], bank, [Math.PI / 2, 0, 0])

      // 3 translucent aquatic pneumatic filing tubes with moving brass/parchment capsules
      for (let t = 0; t < 3; t++) {
        const a = (t / 3) * TAU + Math.PI / 6
        const tx = Math.cos(a) * 0.20
        const tz = Math.sin(a) * 0.20
        k.cyl(k.mats.glass, 0.095, 0.095, 2.18, 10, [tx, 1.44, tz], bank)
        k.cyl(k.mats.water, 0.072, 0.072, 2.14, 8, [tx, 1.44, tz], bank)
        k.torus(k.mats.brass, 0.10, 0.016, 10, [tx, 0.94, tz], bank, [Math.PI / 2, 0, 0])
        k.torus(k.mats.brass, 0.10, 0.016, 10, [tx, 1.94, tz], bank, [Math.PI / 2, 0, 0])

        const cap = k.group(bank, `pneumatic-capsule-${i}-${t}`)
        cap.position.set(tx, 1.35, tz)
        k.cyl(k.mats.parchment, 0.058, 0.058, 0.22, 8, [0, 0, 0], cap)
        k.cyl(k.mats.gold, 0.064, 0.064, 0.05, 8, [0, 0.12, 0], cap)
        k.sphere(k.mats.glowWarm, 0.042, 6, [0, 0.16, 0], cap)
        capsules.push({mesh: cap, phase: spec.phase + t * 1.9, idx: t})
      }

      const agBank = k.arcaneOnly(bank)
      k.oct(k.mats.glowCool, 0.11, [0, 2.86, 0], agBank, [0.8, 1.4, 0.8])

      const sgBank = k.steampunkOnly(bank)
      k.cyl(k.mats.gold, 0.10, 0.10, 0.05, 10, [0, 0.34, 0.38], sgBank, [Math.PI / 2, 0, 0])
      k.torus(k.mats.iron, 0.13, 0.022, 10, [0.36, 1.24, 0], sgBank, [0, Math.PI / 2, 0])
    }

    let triggerPulse = 0

    return {
      trigger() {
        triggerPulse = 1.0
      },
      update(dt, time, state = {}) {
        if (state.frozen) return
        const safeDt = Number.isFinite(dt) && dt > 0 ? Math.min(0.2, dt) : 0
        triggerPulse = Math.max(0, triggerPulse - safeDt * 0.9)

        const ix = readInteraction(state)
        const pulse = Math.max(ix.handoffPulse, triggerPulse)
        const active = ix.mode === 'TELEMETRY_ACTIVE' ? 1 : ix.mode === 'HANDOFF' ? 1.4 : ix.workIntensity

        if (ix.mode === 'USER_FOCUS' && pulse < 0.05) {
          // Turn wheel smoothly toward upright ceremonial trident alignment
          wheel.rotation.z = lerp(wheel.rotation.z, Math.round(wheel.rotation.z / TAU) * TAU, Math.min(1, safeDt * 5))
        } else {
          wheel.rotation.z += safeDt * (0.28 + active * 1.65 + pulse * 2.6)
        }

        hydroCore.rotation.y += safeDt * (0.9 + active * 2.0)
        hydroCore.scale.setScalar(1 + Math.sin(time * 2.2) * 0.1 + ix.focusWeight * 0.18 + pulse * 0.35)

        // Pneumatic capsules drift calmly in IDLE, cycle full height during TELEMETRY_ACTIVE / HANDOFF
        for (const c of capsules) {
          const speed = 0.75 + active * 1.9 + pulse * 2.4
          const amp = 0.24 + active * 0.56
          const base = 1.38 + pulse * 0.42
          c.mesh.position.y = clamp(base + Math.sin(time * speed + c.phase) * amp, 0.58, 2.28)
        }
      },
    }
  },
})

// ============================================================================
// 5. HEPHAESTUS — Volcanic Smithy Forge (terminal / Ancient Greek Foundry)
//    Primary: Iron anvil, animated striking hammer & quench trough
//    Secondary: Black-figure foundry crucibles
// ============================================================================
const HEPHAESTUS_RECIPE = Object.freeze({
  id: 'hephaestus',
  zoneId: 'terminal',
  inlayStyle: 'foundry',
  shellStyle: 'volcanic_foundry',
  entranceId: 'bellows_gate',
  entranceSide: 1,
  buildProps(_THREE, k) {
    const primary = k.group(undefined, 'hephaestus-smithy')
    primary.position.set(-1.05, 0, -1.24)
    primary.rotation.y = 0.20

    // Iron anvil on heavy timber stump (local x = -0.24, world r <= 2.06, z <= -1.46)
    const anvil = k.group(primary, 'hephaestus-anvil')
    anvil.position.set(-0.24, 0, -0.02)
    k.cyl(k.mats.wood, 0.23, 0.26, 0.56, 10, [0, 0.28, 0], anvil)
    k.torus(k.mats.iron, 0.245, 0.018, 12, [0, 0.18, 0], anvil, [Math.PI / 2, 0, 0])
    k.torus(k.mats.iron, 0.235, 0.018, 12, [0, 0.46, 0], anvil, [Math.PI / 2, 0, 0])
    k.box(k.mats.iron, [0.38, 0.08, 0.24], [0, 0.60, 0], anvil)
    k.box(k.mats.iron, [0.22, 0.14, 0.16], [0, 0.71, 0], anvil)
    k.box(k.mats.iron, [0.44, 0.12, 0.22], [0, 0.84, 0], anvil)
    k.cone(k.mats.iron, 0.072, 0.22, 8, [-0.30, 0.86, 0], anvil, [0, 0, Math.PI / 2])
    const ingot = k.box(k.mats.lava, [0.19, 0.055, 0.09], [0.02, 0.93, 0], anvil)

    // Impact sparks orbiting tightly over the ingot (world r stays <= 2.15)
    const sparks = []
    for (let i = 0; i < 4; i++) {
      const a = (i / 4) * TAU + 0.4
      const sp = k.oct(k.mats.glowForge, 0.028, [0.02, 0.96, 0], anvil)
      sparks.push({mesh: sp, angle: a})
    }

    // Animated striking hammer pivoted beside the anvil so head strikes down onto ingot
    const hammerStand = k.group(primary, 'hephaestus-hammer-stand')
    hammerStand.position.set(0.14, 0, -0.02)
    k.cyl(k.mats.iron, 0.06, 0.08, 0.96, 8, [0, 0.48, 0], hammerStand)
    const hammerPivot = k.group(hammerStand, 'hephaestus-hammer-pivot')
    hammerPivot.position.set(0, 0.96, 0)
    k.cyl(k.mats.brass, 0.065, 0.065, 0.14, 8, [0, 0, 0], hammerPivot, [Math.PI / 2, 0, 0])
    // Haft reaches -X by 0.36 toward anvil center (-0.24 - 0.14 = -0.38)
    k.cyl(k.mats.wood, 0.022, 0.024, 0.40, 8, [-0.18, 0, 0], hammerPivot, [0, 0, Math.PI / 2])
    k.box(k.mats.iron, [0.11, 0.17, 0.11], [-0.36, 0, 0], hammerPivot)
    k.box(k.mats.brass, [0.12, 0.035, 0.12], [-0.36, 0, 0], hammerPivot)

    // Quench trough alongside the anvil (local [+0.48, 0, +0.08] -> world r in [1.48, 1.93], z <= -1.45)
    const trough = k.group(primary, 'hephaestus-quench-trough')
    trough.position.set(0.48, 0, 0.08)
    k.box(k.mats.stone, [0.42, 0.40, 0.32], [0, 0.20, 0], trough)
    k.box(k.mats.iron, [0.45, 0.05, 0.35], [0, 0.36, 0], trough)
    k.box(k.mats.water, [0.34, 0.04, 0.24], [0, 0.40, 0], trough)
    const steamPuffs = []
    for (let i = 0; i < 3; i++) {
      const puff = k.sphere(k.mats.glass, 0.045, 6, [(i - 1) * 0.10, 0.48 + i * 0.08, 0], trough)
      steamPuffs.push({mesh: puff, offset: i * 0.33, x: (i - 1) * 0.10})
    }

    // Arcane-only volcanic rune ring around hammer pivot & glowing magma shards
    const agPrim = k.arcaneOnly(primary)
    const agForgeRing = k.torus(k.mats.glowForge, 0.24, 0.018, 14, [-0.24, 0.96, -0.02], agPrim, [Math.PI / 2, 0, 0])
    k.oct(k.mats.lava, 0.075, [-0.52, 0.18, -0.02], agPrim, [0.7, 1.5, 0.7])
    k.oct(k.mats.crystal, 0.065, [0.14, 1.18, -0.02], agPrim, [0.7, 1.3, 0.7])

    // Steampunk-only brass trip-hammer cam-wheel & bellows air-nozzle
    const sgPrim = k.steampunkOnly(primary)
    const camWheel = k.torus(k.mats.brass, 0.17, 0.026, 14, [0.14, 0.72, -0.10], sgPrim)
    k.box(k.mats.iron, [0.28, 0.03, 0.03], [0, 0, 0], camWheel)
    k.box(k.mats.iron, [0.03, 0.28, 0.03], [0, 0, 0], camWheel)
    k.cone(k.mats.brass, 0.055, 0.22, 8, [0.08, 0.86, -0.16], sgPrim, [Math.PI / 2, 0, 0.4])

    // Secondary flank props: Black-figure foundry crucibles (r >= 6.85, z <= -0.95)
    // Entrance is on +1 side (+7.25, 0, -5.6), so rear extra crucible sits on -1 side
    const flankSpecs = [
      {pos: [-7.05, 0, -0.85], rotY: 0.34, phase: 0},
      {pos: [7.05, 0, -0.85], rotY: -0.34, phase: 2.1},
      {pos: [-7.05, 0, -3.30], rotY: 0.62, phase: 4.2},
    ]
    const crucibles = []
    for (let i = 0; i < flankSpecs.length; i++) {
      const spec = flankSpecs[i]
      const cr = k.group(undefined, `hephaestus-crucible-${i}`)
      cr.position.set(spec.pos[0], spec.pos[1], spec.pos[2])
      cr.rotation.y = spec.rotY

      // Greek black-figure krater/amphora crucible profile on stone hearth plinth
      k.cyl(k.mats.stone, 0.40, 0.46, 0.34, 8, [0, 0.17, 0], cr)
      k.cyl(k.mats.iron, 0.34, 0.24, 0.46, 12, [0, 0.56, 0], cr)
      // Terracotta red black-figure frieze band
      k.cyl(k.mats.roof, 0.37, 0.35, 0.26, 12, [0, 0.90, 0], cr)
      k.cyl(k.mats.iron, 0.31, 0.36, 0.24, 12, [0, 1.14, 0], cr)
      k.torus(k.mats.gold, 0.31, 0.032, 14, [0, 1.26, 0], cr, [Math.PI / 2, 0, 0])
      // Twin bronze pouring handles
      for (const side of [-1, 1]) {
        k.arch(k.mats.brass, 0.14, 0.025, 10, [side * 0.34, 1.02, 0], cr, [0, 0, -side * Math.PI / 2])
      }
      // Brimming molten metal pool + rising glow ember
      k.cyl(k.mats.lava, 0.27, 0.25, 0.08, 12, [0, 1.24, 0], cr)
      const moltenGlow = k.oct(k.mats.glowForge, 0.11, [0, 1.44, 0], cr, [0.85, 1.35, 0.85])
      crucibles.push({moltenGlow, phase: spec.phase})

      const agCr = k.arcaneOnly(cr)
      k.torus(k.mats.glowForge, 0.36, 0.016, 14, [0, 1.48, 0], agCr, [Math.PI / 2, 0, 0])

      const sgCr = k.steampunkOnly(cr)
      k.cyl(k.mats.iron, 0.045, 0.055, 2.08, 8, [0, 1.04, -0.40], sgCr)
      k.box(k.mats.iron, [0.10, 0.09, 0.56], [0, 2.04, -0.14], sgCr)
      k.torus(k.mats.brass, 0.11, 0.022, 10, [0, 1.92, 0.08], sgCr, [0, Math.PI / 2, 0])
    }

    let triggerPulse = 0
    let strikePhase = 0

    return {
      trigger() {
        triggerPulse = 1.0
      },
      update(dt, time, state = {}) {
        if (state.frozen) return
        const safeDt = Number.isFinite(dt) && dt > 0 ? Math.min(0.2, dt) : 0
        triggerPulse = Math.max(0, triggerPulse - safeDt * 0.9)

        const ix = readInteraction(state)
        const pulse = Math.max(ix.handoffPulse, triggerPulse)
        const forging = ix.mode === 'TELEMETRY_ACTIVE' || ix.mode === 'HANDOFF' || triggerPulse > 0.05

        // Hammer animation: brisk rhythmic strikes in TELEMETRY_ACTIVE/HANDOFF, poised upright in USER_FOCUS, calm idle tap
        strikePhase += safeDt * (forging ? 5.2 + pulse * 3.5 : 1.15)
        let targetAngle = -0.32
        let impact = 0
        if (ix.mode === 'USER_FOCUS' && pulse < 0.05) {
          targetAngle = -0.52
        } else if (forging) {
          // Sharp downstroke onto ingot (angle = 0.02) and high lift (-0.88)
          const cycle = (strikePhase % TAU) / TAU
          const lift = cycle < 0.65 ? Math.sin((cycle / 0.65) * Math.PI * 0.5) : Math.max(0, 1 - (cycle - 0.65) / 0.18)
          targetAngle = 0.02 - lift * 0.88
          impact = cycle >= 0.78 && cycle <= 0.98 ? 1 - (cycle - 0.78) / 0.2 : 0
        } else {
          targetAngle = -0.28 - Math.sin(strikePhase) * 0.14
        }
        hammerPivot.rotation.z = lerp(hammerPivot.rotation.z, targetAngle, Math.min(1, safeDt * 18 + 0.15))
        camWheel.rotation.z -= safeDt * (forging ? 3.2 : 0.45)

        // Heated ingot pulse & impact sparks
        const ingotPulse = 1 + Math.sin(time * 3.0) * 0.06 + impact * 0.22 + pulse * 0.25
        ingot.scale.set(ingotPulse, 1 + impact * 0.18, ingotPulse)

        const burst = Math.max(impact, pulse * 0.85)
        for (let i = 0; i < sparks.length; i++) {
          const sp = sparks[i]
          const spread = 0.05 + burst * 0.16
          const a = sp.angle + time * 1.4
          sp.mesh.position.set(0.02 + Math.cos(a) * spread, 0.96 + burst * (0.14 + (i % 2) * 0.08), Math.sin(a) * spread)
          sp.mesh.scale.setScalar(0.35 + burst * 1.1)
        }

        // Quench trough rising steam puffs
        for (const p of steamPuffs) {
          const c = (time * (0.45 + (forging ? 0.55 : 0)) + p.offset) % 1
          p.mesh.position.set(p.x, 0.44 + c * 0.42, 0)
          p.mesh.scale.setScalar((0.55 + c * 0.65) * (1 - c * 0.45))
        }

        agForgeRing.rotation.z += safeDt * (0.6 + (forging ? 1.8 : 0) + pulse * 1.5)

        for (const cr of crucibles) {
          const s = 1 + Math.sin(time * 2.8 + cr.phase) * 0.12 + pulse * 0.38
          cr.moltenGlow.position.y = 1.44 + Math.sin(time * 2.1 + cr.phase) * 0.05 + pulse * 0.22
          cr.moltenGlow.scale.set(0.85 * s, 1.35 * s, 0.85 * s)
        }
      },
    }
  },
})

// ============================================================================
// 6. SUN WUKONG — Alchemy Furnace Chamber (terminal / Chinese Taoist Alchemy)
//    Primary: Extensible Ruyi Jingu Bang staff (STRICT null-honest VRAM scaling)
//    Secondary: Taoist alchemy cauldron & red fulu talismans
// ============================================================================
const RUYI_NEUTRAL_LEN = 1.05
const RUYI_MIN_LEN = 0.65
const RUYI_MAX_LEN = 2.30

const SUN_WUKONG_RECIPE = Object.freeze({
  id: 'sun_wukong',
  zoneId: 'terminal',
  inlayStyle: 'foundry',
  shellStyle: 'volcanic_foundry',
  entranceId: 'bellows_gate',
  entranceSide: -1,
  buildProps(_THREE, k) {
    const primary = k.group(undefined, 'sun-wukong-ruyi-staff')
    primary.position.set(1.16, 0, -1.26)
    primary.rotation.y = -0.26

    // Carved cloud-lotus stone & vermilion pedestal (max radius <= 0.45)
    k.cyl(k.mats.stone, 0.40, 0.44, 0.14, 10, [0, 0.07, 0], primary)
    k.cyl(k.mats.roof, 0.30, 0.35, 0.12, 10, [0, 0.20, 0], primary)
    k.torus(k.mats.gold, 0.32, 0.025, 16, [0, 0.26, 0], primary, [Math.PI / 2, 0, 0])

    // Bottom golden imperial band (Jingu hoop) fixed on pedestal
    const bottomBand = k.group(primary, 'ruyi-bottom-band')
    bottomBand.position.set(0, 0.26, 0)
    k.cyl(k.mats.gold, 0.105, 0.105, 0.24, 12, [0, 0.12, 0], bottomBand)
    k.torus(k.mats.gold, 0.115, 0.02, 14, [0, 0.04, 0], bottomBand, [Math.PI / 2, 0, 0])
    k.torus(k.mats.gold, 0.115, 0.02, 14, [0, 0.22, 0], bottomBand, [Math.PI / 2, 0, 0])

    // Extensible central shaft scaled cleanly along Y from y = 0.50 (strictly vertical -> r constant)
    const shaftScaleGroup = k.group(primary, 'ruyi-staff-extensible')
    shaftScaleGroup.position.set(0, 0.50, 0)
    k.cyl(k.mats.roof, 0.078, 0.078, 1.0, 12, [0, 0.50, 0], shaftScaleGroup)
    k.cyl(k.mats.iron, 0.084, 0.084, 0.12, 10, [0, 0.50, 0], shaftScaleGroup)
    const glowStripA = k.box(k.mats.glowForge, [0.024, 0.96, 0.162], [0, 0.50, 0], shaftScaleGroup)
    const glowStripB = k.box(k.mats.glowForge, [0.162, 0.96, 0.024], [0, 0.50, 0], shaftScaleGroup)
    glowStripA.name = 'ruyi-glow-strip-a'
    glowStripB.name = 'ruyi-glow-strip-b'
    glowStripA.visible = glowStripB.visible = false
    shaftScaleGroup.scale.y = RUYI_NEUTRAL_LEN

    // Top golden imperial band & glowing finial cap sliding cleanly with shaft length
    const topBand = k.group(primary, 'ruyi-top-band')
    topBand.position.set(0, 0.50 + RUYI_NEUTRAL_LEN, 0)
    k.cyl(k.mats.gold, 0.105, 0.105, 0.24, 12, [0, 0.12, 0], topBand)
    k.torus(k.mats.gold, 0.115, 0.02, 14, [0, 0.02, 0], topBand, [Math.PI / 2, 0, 0])
    k.torus(k.mats.gold, 0.115, 0.02, 14, [0, 0.22, 0], topBand, [Math.PI / 2, 0, 0])
    const topFinial = k.oct(k.mats.glowForge, 0.08, [0, 0.34, 0], topBand, [0.9, 1.35, 0.9])

    // Arcane-only swirling Taoist cloud-halo & Bagua talisman shards
    const agPrim = k.arcaneOnly(primary)
    const cloudHalo = k.group(agPrim, 'wukong-cloud-halo')
    cloudHalo.position.set(0, 1.02, 0)
    k.torus(k.mats.gold, 0.34, 0.02, 18, [0, 0, 0], cloudHalo, [0.42, 0, 0])
    k.torus(k.mats.glowWarm, 0.28, 0.014, 16, [0, 0, 0], cloudHalo, [-0.42, 0.6, 0])
    for (let i = 0; i < 4; i++) {
      const a = (i / 4) * TAU
      k.oct(k.mats.crystal, 0.052, [Math.cos(a) * 0.34, 0, Math.sin(a) * 0.34], cloudHalo)
    }

    // Steampunk-only brass hydraulic elevation collar, vernier rods & rack-and-pinion gear
    const sgPrim = k.steampunkOnly(primary)
    k.cyl(k.mats.brass, 0.16, 0.19, 0.36, 10, [0, 0.44, 0], sgPrim)
    const pinionGear = k.torus(k.mats.gold, 0.13, 0.024, 12, [0.22, 0.54, 0], sgPrim)
    for (const side of [-1, 1]) {
      k.cyl(k.mats.iron, 0.022, 0.022, 1.48, 6, [side * 0.24, 0.98, 0], sgPrim)
    }

    // Secondary flank prop A (Right flank [7.05, 0, -0.85]): Taoist Alchemy Cauldron (Bagua Lu)
    const cauldronGroup = k.group(undefined, 'wukong-alchemy-cauldron')
    cauldronGroup.position.set(7.05, 0, -0.85)
    cauldronGroup.rotation.y = -0.34
    k.cyl(k.mats.stone, 0.42, 0.48, 0.18, 8, [0, 0.09, 0], cauldronGroup)
    for (let i = 0; i < 3; i++) {
      const a = (i / 3) * TAU
      k.cyl(k.mats.iron, 0.045, 0.06, 0.56, 8, [Math.cos(a) * 0.28, 0.44, Math.sin(a) * 0.28], cauldronGroup)
    }
    k.sphere(k.mats.iron, 0.42, 12, [0, 0.92, 0], cauldronGroup, [1.0, 0.78, 1.0])
    k.torus(k.mats.gold, 0.38, 0.032, 16, [0, 1.18, 0], cauldronGroup, [Math.PI / 2, 0, 0])
    for (const side of [-1, 1]) {
      k.arch(k.mats.gold, 0.14, 0.026, 10, [side * 0.36, 1.24, 0], cauldronGroup)
    }
    k.cyl(k.mats.lava, 0.29, 0.26, 0.08, 12, [0, 1.20, 0], cauldronGroup)
    const cauldronLid = k.group(cauldronGroup, 'wukong-cauldron-lid')
    cauldronLid.position.set(0, 1.44, 0)
    k.cone(k.mats.brass, 0.34, 0.30, 8, [0, 0.15, 0], cauldronLid)
    k.sphere(k.mats.gold, 0.07, 8, [0, 0.34, 0], cauldronLid)
    const elixirEmbers = []
    for (let i = 0; i < 3; i++) {
      const a = (i / 3) * TAU
      const em = k.oct(k.mats.glowForge, 0.05, [Math.cos(a) * 0.16, 1.32, Math.sin(a) * 0.16], cauldronGroup)
      elixirEmbers.push({mesh: em, angle: a, offset: i * 0.33})
    }

    const agCaul = k.arcaneOnly(cauldronGroup)
    const agBagua = k.torus(k.mats.glowForge, 0.42, 0.018, 8, [0, 1.66, 0], agCaul, [Math.PI / 2, 0, 0])

    const sgCaul = k.steampunkOnly(cauldronGroup)
    k.cyl(k.mats.brass, 0.032, 0.032, 0.62, 6, [0.36, 1.56, 0], sgCaul)
    k.cyl(k.mats.glass, 0.11, 0.11, 0.36, 8, [0.46, 0.96, 0], sgCaul)
    k.torus(k.mats.brass, 0.10, 0.018, 10, [0.46, 1.14, 0], sgCaul, [Math.PI / 2, 0, 0])

    // Secondary flank prop B (Left flank [-7.35, 0, -1.55]): Red Fulu Talisman Rack
    const fuluStrips = []
    const buildFuluRack = (name, pos, rotY, stripCount, phaseBase) => {
      const rack = k.group(undefined, name)
      rack.position.set(pos[0], pos[1], pos[2])
      rack.rotation.y = rotY

      const halfW = stripCount === 4 ? 0.44 : 0.32
      k.box(k.mats.stone, [halfW * 2 + 0.16, 0.16, 0.38], [0, 0.08, 0], rack)
      k.cyl(k.mats.wood, 0.05, 0.06, 2.02, 8, [-halfW, 1.14, 0], rack)
      k.cyl(k.mats.wood, 0.05, 0.06, 2.02, 8, [halfW, 1.14, 0], rack)
      // Upturned Chinese lacquer eaves beam
      k.box(k.mats.roof, [halfW * 2 + 0.32, 0.12, 0.24], [0, 2.16, 0], rack)
      k.box(k.mats.gold, [halfW * 2 + 0.18, 0.05, 0.12], [0, 1.94, 0], rack)

      for (let i = 0; i < stripCount; i++) {
        const t = stripCount === 1 ? 0 : (i / (stripCount - 1)) * 2 - 1
        const pivot = k.group(rack, `${name}-fulu-${i}`)
        pivot.position.set(t * (halfW - 0.12), 1.90, 0)
        // Red fulu talisman parchment banner + gold cap + glowing cinnabar seal script
        k.box(k.mats.gold, [0.14, 0.04, 0.03], [0, -0.02, 0], pivot)
        k.box(k.mats.roof, [0.13, 0.58, 0.02], [0, -0.33, 0], pivot)
        k.box(k.mats.lava, [0.09, 0.46, 0.024], [0, -0.33, 0], pivot)
        k.box(k.mats.glowForge, [0.038, 0.34, 0.028], [0, -0.33, 0], pivot)
        fuluStrips.push({pivot, phase: phaseBase + i * 0.9})
      }

      const agRack = k.arcaneOnly(rack)
      k.oct(k.mats.glowForge, 0.075, [-halfW - 0.08, 2.30, 0], agRack)
      k.oct(k.mats.glowForge, 0.075, [halfW + 0.08, 2.30, 0], agRack)

      const sgRack = k.steampunkOnly(rack)
      k.torus(k.mats.brass, 0.11, 0.02, 10, [halfW + 0.08, 1.94, 0], sgRack, [0, Math.PI / 2, 0])
      k.cyl(k.mats.iron, 0.06, 0.06, 0.18, 8, [-halfW, 0.42, 0.12], sgRack)
      return rack
    }

    buildFuluRack('wukong-fulu-rack-left', [-7.05, 0, -0.85], 0.34, 4, 0)
    // Secondary flank prop C (Rear-right [7.05, 0, -3.30], opposite entranceSide: -1): Fulu Seal Stand
    buildFuluRack('wukong-fulu-rack-rear', [7.05, 0, -3.30], -0.62, 2, 3.1)

    let currentLen = RUYI_NEUTRAL_LEN
    let triggerPulse = 0

    return {
      trigger() {
        triggerPulse = 1.0
      },
      update(dt, time, state = {}) {
        if (state.frozen) return
        const safeDt = Number.isFinite(dt) && dt > 0 ? Math.min(0.2, dt) : 0
        triggerPulse = Math.max(0, triggerPulse - safeDt * 0.9)

        const ix = readInteraction(state)
        const pulse = Math.max(ix.handoffPulse, triggerPulse)
        const active = ix.mode === 'TELEMETRY_ACTIVE' ? 1 : ix.mode === 'HANDOFF' ? 1.3 : ix.workIntensity

        // STRICT NULL-HONEST VRAM SCALING:
        // Only scales from real finite state.telemetry.gpu.vram_used_gb / vram_total_gb.
        // Never synthesizes fake readings when null/missing.
        const vramRatio = readRealVramRatio(state)
        glowStripA.visible = glowStripB.visible = vramRatio !== null
        const targetLen = vramRatio === null
          ? RUYI_NEUTRAL_LEN
          : RUYI_MIN_LEN + vramRatio * (RUYI_MAX_LEN - RUYI_MIN_LEN)

        currentLen = safeDt > 0
          ? lerp(currentLen, targetLen, Math.min(1, safeDt * 6))
          : targetLen
        shaftScaleGroup.scale.y = currentLen
        topBand.position.y = 0.50 + currentLen

        // Subtle golden band & finial animation (never fakes staff length)
        bottomBand.rotation.y += safeDt * (0.4 + active * 1.4 + pulse * 1.8)
        topBand.rotation.y -= safeDt * (0.5 + active * 1.6 + pulse * 2.0)
        const fs = 1 + Math.sin(time * 2.8) * 0.08 + pulse * 0.36
        topFinial.scale.set(0.9 * fs, 1.35 * fs, 0.9 * fs)

        // Cloud halo & steampunk pinion gear
        cloudHalo.rotation.y += safeDt * (0.65 + active * 1.5 + pulse * 1.8)
        cloudHalo.rotation.x = lerp(cloudHalo.rotation.x, ix.focusWeight * 0.42, Math.min(1, safeDt * 6 + 0.08))
        cloudHalo.position.y = 0.50 + currentLen * 0.55
        pinionGear.rotation.z += safeDt * ((targetLen - currentLen) * 6 + (active * 0.8))

        // Taoist alchemy cauldron simmer & lid hover
        cauldronLid.position.y = 1.44 + Math.sin(time * (2.2 + active * 2.4)) * (0.025 + active * 0.03) + pulse * 0.14
        agBagua.rotation.z += safeDt * (0.5 + active * 1.3 + pulse * 1.6)
        for (const e of elixirEmbers) {
          const c = (time * (0.5 + active * 0.7) + e.offset) % 1
          const a = e.angle + c * 1.6
          e.mesh.position.set(Math.cos(a) * 0.18, 1.24 + c * 0.62, Math.sin(a) * 0.18)
          e.mesh.scale.setScalar((1 - c * 0.55) * (1 + pulse * 0.45))
        }

        // Red fulu talisman gentle furnace-draft sway
        for (const f of fuluStrips) {
          f.pivot.rotation.x = Math.sin(time * (1.8 + active * 1.4) + f.phase) * (0.08 + active * 0.09 + pulse * 0.16)
          f.pivot.rotation.z = Math.cos(time * 1.3 + f.phase) * (0.04 + ix.focusWeight * 0.06)
        }
      },
    }
  },
})

function makeRoomFactory(recipe) {
  return (THREE, opts) => createGodRealmRoom(THREE, recipe, opts)
}

export const CROWN_SPINE_ROOMS = Object.freeze({
  genie: makeRoomFactory(GENIE_RECIPE),
  zeus: makeRoomFactory(ZEUS_RECIPE),
  prometheus: makeRoomFactory(PROMETHEUS_RECIPE),
  poseidon: makeRoomFactory(POSEIDON_RECIPE),
  hephaestus: makeRoomFactory(HEPHAESTUS_RECIPE),
  sun_wukong: makeRoomFactory(SUN_WUKONG_RECIPE),
})
