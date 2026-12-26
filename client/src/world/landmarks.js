// Shared dual-theme materials and all 13 stylized World Tree zone diorama platforms.
// Switching between 'arcane' and 'steampunk' mutates material properties & toggles sub-group
// visibility in O(1) — zero shader recompiles and zero extra lights on Level 0.
import {THEMES, normalizeTheme} from './themes.js'
import {createCharacterDiorama} from './diorama.js'
import {createGeometryTracker, buildPerimeterShell, buildCulturalEntrance} from './shells.js'
import {tagAsciiMaterial} from '../../../scaffold/interface/genesis/arena/realm-ascii-shader.mjs'

const TAU = Math.PI * 2
const FIXED_TRANSPARENT = new Set(['glass', 'water'])

function applyMatSpec(mat, spec) {
  if (!mat || !spec) return
  if (spec.color) mat.color.set(spec.color)
  if (spec.roughness !== undefined && 'roughness' in mat) mat.roughness = spec.roughness
  if (spec.metalness !== undefined && 'metalness' in mat) mat.metalness = spec.metalness
  if ('emissive' in mat) {
    if (spec.emissive) mat.emissive.set(spec.emissive)
    else mat.emissive.set('#000000')
    mat.emissiveIntensity = spec.emissiveIntensity ?? (spec.emissive ? 1 : 0)
  }
}

export function createThemeMaterials(THREE, initialTheme = 'arcane') {
  const theme = THEMES[normalizeTheme(initialTheme)]
  const map = {}
  for (const [key, spec] of Object.entries(theme.materials)) {
    const isTransparent = FIXED_TRANSPARENT.has(key)
    const mat = new THREE.MeshStandardMaterial({
      color: spec.color,
      roughness: spec.roughness ?? 0.65,
      metalness: spec.metalness ?? 0.1,
      emissive: spec.emissive ?? '#000000',
      emissiveIntensity: spec.emissiveIntensity ?? 0,
      transparent: isTransparent,
      opacity: key === 'water' ? 0.84 : key === 'glass' ? 0.56 : 1,
      side: key === 'water' ? THREE.DoubleSide : THREE.FrontSide,
    })
    if (!isTransparent) {
      const asciiKind = /brass|gold|metal|iron|copper|steel|chrome|glow|crystal|ember/i.test(key) || (spec.metalness ?? 0) >= 0.45
        ? 'metal'
        : /leaf|foliage|moss|vine|grass/i.test(key)
          ? 'foliage'
          : /cloth|parchment|banner|velvet|silk/i.test(key)
            ? 'character'
            : 'stone'
      tagAsciiMaterial(mat, asciiKind)
    }
    map[key] = mat
  }

  let current = theme.id
  return {
    ...map,
    get theme() { return current },
    applyTheme(id) {
      const next = THEMES[normalizeTheme(id)]
      current = next.id
      for (const [key, spec] of Object.entries(next.materials)) {
        applyMatSpec(map[key], spec)
      }
      return current
    },
    dispose() {
      for (const mat of Object.values(map)) mat.dispose()
    },
  }
}

function makeZoneKit(THREE, root, mats, lean) {
  return createGeometryTracker(THREE, root, mats, lean)
}

function buildDeck(THREE, k, zone) {
  const r = zone.radius
  const isSpine = zone.id === 'file_system'
  const isRoot = zone.stratum === -1

  // Shared top floor slab so avatars always stand solidly in both themes.
  const floorMat = isRoot ? k.mats.stone : k.mats.wood
  k.cyl(floorMat, r, r * 0.96, 0.34, 24, [0, 0.08, 0])
  k.torus(k.mats.brass, r * 0.99, 0.08, 28, [0, 0.24, 0], undefined, [Math.PI / 2, 0, 0])

  // Arcane organic underside crust
  const ag = k.arcaneOnly()
  if (isRoot) {
    k.cyl(k.mats.stone, r * 1.04, r * 1.08, 0.42, 20, [0, -0.25, 0], ag)
  } else {
    k.cone(k.mats.stone, r * 0.98, isSpine ? 1.05 : 1.75, 11, [0, isSpine ? -0.58 : -0.92, 0], ag, [Math.PI, 0, 0])
    k.torus(k.mats.wood, r * 0.92, 0.14, 18, [0, -0.1, 0], ag, [Math.PI / 2, 0, 0])
  }

  // Steampunk riveted iron/brass underside gallery + corner railing posts
  const sg = k.steampunkOnly()
  k.cyl(k.mats.iron, r * 1.02, r * 0.86, 0.56, 20, [0, -0.22, 0], sg)
  k.torus(k.mats.brass, r * 0.88, 0.085, 24, [0, -0.44, 0], sg, [Math.PI / 2, 0, 0])
  const posts = isSpine ? 6 : 8
  for (let i = 0; i < posts; i++) {
    const a = (i / posts) * TAU + 0.35
    if (Math.cos(a) > 0.72) continue // keep front view unobstructed
    const px = Math.sin(a) * (r * 0.96), pz = Math.cos(a) * (r * 0.96)
    k.cyl(k.mats.iron, 0.045, 0.055, 0.62, 6, [px, 0.55, pz], sg)
    k.sphere(k.mats.gold, 0.065, 8, [px, 0.88, pz], sg)
  }
}

function buildHiveAi(THREE, k) {
  const anim = {orb: null, rings: [], monoliths: [], pulses: []}
  // Central dais + Arabian girih star ring + Prometheus eternal brazier
  k.cyl(k.mats.stone, 1.55, 1.9, 0.36, 18, [0, 0.36, 0.1])
  k.torus(k.mats.gold, 1.62, 0.07, 28, [0, 0.54, 0.1], undefined, [Math.PI / 2, 0, 0])
  for (let i = 0; i < 8; i++) {
    const a = (i / 8) * TAU
    k.box(k.mats.gold, [0.09, 0.03, 0.85], [Math.sin(a) * 2.15, 0.27, 0.1 + Math.cos(a) * 2.15], undefined, [0, a, 0])
  }
  k.cyl(k.mats.brass, 0.34, 0.24, 0.68, 10, [2.15, 0.58, 0.55])
  k.oct(k.mats.glowForge, 0.22, [2.15, 1.06, 0.55])

  const ag = k.arcaneOnly()
  anim.orb = k.sphere(k.mats.glowCrown, 0.78, 16, [0, 2.35, 0.1], ag)
  k.torus(k.mats.crystal, 1.25, 0.055, 24, [0, 2.35, 0.1], ag, [Math.PI * 0.35, 0.2, 0])
  for (let i = 0; i < 8; i++) {
    const a = (i / 8) * TAU
    if (Math.abs(Math.sin(a)) < 0.2 && Math.cos(a) > 0) continue
    const mono = k.oct(k.mats.crystal, 0.32, [Math.sin(a) * 2.1, 1.45, 0.1 + Math.cos(a) * 1.55], ag, [0.65, 2.5, 0.65])
    anim.monoliths.push(mono)
  }

  const sg = k.steampunkOnly()
  k.sphere(k.mats.glowCrown, 0.82, 16, [0, 2.35, 0.1], sg)
  const r1 = k.torus(k.mats.brass, 1.18, 0.075, 28, [0, 2.35, 0.1], sg, [0.4, 0, 0])
  const r2 = k.torus(k.mats.gold, 1.45, 0.06, 28, [0, 2.35, 0.1], sg, [Math.PI / 2, 0.45, 0])
  const r3 = k.torus(k.mats.iron, 1.68, 0.055, 28, [0, 2.35, 0.1], sg, [0.15, Math.PI / 3, 0.3])
  anim.rings.push(r1, r2, r3)
  k.cyl(k.mats.iron, 0.18, 0.24, 1.7, 8, [-2.55, 1.1, -0.75], sg)
  k.cyl(k.mats.iron, 0.18, 0.24, 1.9, 8, [2.55, 1.2, -0.75], sg)

  return {
    update(dt, t, state) {
      const boost = state.pulse > 0 ? 1 + state.pulse * 2.2 : 1
      if (anim.orb) {
        anim.orb.position.y = 2.35 + Math.sin(t * 1.8) * 0.14
        anim.orb.scale.setScalar(1 + Math.sin(t * 3.1) * 0.04 + state.pulse * 0.18)
      }
      anim.rings.forEach((r, i) => {
        r.rotation.y += dt * (0.4 + i * 0.25) * (i % 2 ? -1 : 1) * boost
        r.rotation.x += dt * (0.2 + i * 0.12) * boost
      })
      anim.monoliths.forEach((m, i) => {
        m.position.y = 1.45 + Math.sin(t * 1.4 + i * 0.9) * 0.1
      })
    },
  }
}

function buildFileSystem(THREE, k) {
  // Stacked filing cabinets flanking the central hollow trunk recess + animated brass lift carriage.
  for (const sx of [-1, 1]) {
    k.box(k.mats.wood, [0.76, 2.35, 0.62], [sx * 1.38, 1.35, -0.35])
    for (let row = 0; row < 4; row++) {
      k.box(k.mats.brass, [0.58, 0.08, 0.08], [sx * 1.38, 0.58 + row * 0.5, -0.02])
    }
    // Warm hanging lantern
    k.cyl(k.mats.iron, 0.025, 0.025, 0.45, 6, [sx * 1.15, 2.7, 0.45])
    k.sphere(k.mats.glowWarm, 0.16, 10, [sx * 1.15, 2.42, 0.45])
  }
  // Vertical brass lift rail & animated carriage
  k.box(k.mats.iron, [0.1, 4.4, 0.1], [-0.55, 1.65, -0.82])
  k.box(k.mats.iron, [0.1, 4.4, 0.1], [0.55, 1.65, -0.82])
  const lift = k.group(undefined, 'trunk-lift')
  k.box(k.mats.brass, [0.95, 0.12, 0.68], [0, 0, -0.58], lift)
  k.box(k.mats.wood, [0.84, 0.9, 0.1], [0, 0.5, -0.88], lift)
  k.sphere(k.mats.glowWarm, 0.14, 8, [0, 1.05, -0.52], lift)
  let liftLevel = 0
  let liftY = 0.32
  return {
    trigger() { liftLevel = (liftLevel + 1) % 3 },
    update(dt, t) {
      const target = [0.32, 1.55, 2.85][liftLevel]
      liftY += (target - liftY) * Math.min(1, dt * 3.5)
      lift.position.y = liftY + Math.sin(t * 1.2) * 0.03
    },
  }
}

function buildCreative(THREE, k) {
  // Fairytale castle studio (Arcane) vs glasshouse artisan workshop (Steampunk)
  const ag = k.arcaneOnly()
  k.box(k.mats.stone, [2.1, 1.55, 1.05], [-0.45, 1.0, -1.25], ag)
  k.cyl(k.mats.stone, 0.36, 0.4, 2.25, 10, [-1.45, 1.35, -1.15], ag)
  k.cone(k.mats.roof, 0.54, 1.15, 10, [-1.45, 2.95, -1.15], ag)
  k.cyl(k.mats.stone, 0.36, 0.4, 2.55, 10, [0.55, 1.5, -1.25], ag)
  k.cone(k.mats.roof, 0.56, 1.25, 10, [0.55, 3.2, -1.25], ag)
  k.sphere(k.mats.gold, 0.62, 12, [-0.45, 2.1, -1.25], ag, [1, 0.85, 1])

  const sg = k.steampunkOnly()
  k.box(k.mats.wood, [2.5, 1.3, 1.15], [-0.35, 0.88, -1.25], sg)
  k.box(k.mats.glass, [2.4, 0.8, 1.05], [-0.35, 1.85, -1.25], sg, [0, 0, 0])
  k.box(k.mats.iron, [2.6, 0.14, 1.25], [-0.35, 1.48, -1.25], sg)
  k.cyl(k.mats.stone, 0.35, 0.42, 1.75, 10, [1.5, 1.1, -1.05], sg)
  k.sphere(k.mats.glowForge, 0.22, 10, [1.5, 0.68, -0.68], sg)

  // Foreground easel & oversized painter's palette (shared)
  const easel = k.group(undefined, 'studio-easel')
  easel.position.set(1.25, 0.25, 0.25)
  easel.rotation.y = -0.35
  k.cyl(k.mats.wood, 0.045, 0.055, 1.65, 6, [-0.28, 0.82, 0], easel, [0, 0, -0.1])
  k.cyl(k.mats.wood, 0.045, 0.055, 1.65, 6, [0.28, 0.82, 0], easel, [0, 0, 0.1])
  k.box(k.mats.wood, [0.95, 0.08, 0.14], [0, 0.72, 0.06], easel)
  k.box(k.mats.parchment, [0.82, 1.02, 0.06], [0, 1.26, 0.04], easel)
  const palette = k.cyl(k.mats.wood, 0.62, 0.62, 0.09, 16, [-1.55, 0.82, 0.42], undefined, [Math.PI / 2 - 0.3, 0.4, 0])
  k.sphere(k.mats.glowForge, 0.11, 8, [-1.8, 0.98, 0.56])
  k.sphere(k.mats.glowCool, 0.11, 8, [-1.45, 1.08, 0.52])
  k.sphere(k.mats.glowCrown, 0.11, 8, [-1.32, 0.72, 0.62])
  return {
    update(_dt, t) {
      palette.position.y = 0.82 + Math.sin(t * 1.4) * 0.04
    },
  }
}

function buildBrowser(THREE, k) {
  // Rotating brass armillary sphere + telescope + celestial globe + mini ringed planet
  const arm = k.group(undefined, 'armillary')
  arm.position.set(0, 1.75, -0.45)
  k.cyl(k.mats.brass, 0.25, 0.52, 1.15, 12, [0, 0.78, -0.45])
  const r1 = k.torus(k.mats.gold, 1.12, 0.06, 28, [0, 0, 0], arm, [0.25, 0, 0])
  const r2 = k.torus(k.mats.brass, 0.9, 0.055, 24, [0, 0, 0], arm, [Math.PI / 2, 0.4, 0])
  const r3 = k.torus(k.mats.gold, 0.68, 0.05, 20, [0, 0, 0], arm, [0.5, Math.PI / 3, 0])
  k.sphere(k.mats.glowCrown, 0.24, 12, [0, 0, 0], arm)

  // Telescope on tripod
  k.cyl(k.mats.brass, 0.09, 0.16, 1.55, 10, [-1.55, 1.42, 0.1], undefined, [0, 0.2, -0.82])
  k.cyl(k.mats.wood, 0.04, 0.05, 1.25, 6, [-1.55, 0.78, 0.1])

  // Illuminated globe
  const globe = k.sphere(k.mats.glass, 0.44, 14, [1.55, 1.32, 0.05])
  k.cyl(k.mats.brass, 0.1, 0.28, 0.8, 10, [1.55, 0.62, 0.05])

  // Orbiting mini Saturn
  const planet = k.group(undefined, 'mini-planet')
  planet.position.set(1.85, 2.7, -1.1)
  k.sphere(k.mats.gold, 0.28, 12, [0, 0, 0], planet)
  k.torus(k.mats.parchment, 0.52, 0.04, 24, [0, 0, 0], planet, [Math.PI * 0.4, 0.35, 0])

  let spinBoost = 0
  return {
    trigger() { spinBoost = 2.4 },
    update(dt, t) {
      spinBoost = Math.max(0, spinBoost - dt * 0.9)
      const s = 1 + spinBoost * 2.2
      r1.rotation.y += dt * 0.35 * s
      r2.rotation.x += dt * 0.52 * s
      r3.rotation.z -= dt * 0.64 * s
      globe.rotation.y += dt * 0.28
      planet.position.y = 2.7 + Math.sin(t * 1.1) * 0.12
      planet.rotation.y += dt * 0.32
    },
  }
}

function buildNotes(THREE, k) {
  // Curved towering library bookshelves + rolling ladder + reading desk & glowing lamp
  for (let i = -1; i <= 1; i++) {
    const a = i * 0.58
    const shelf = k.group(undefined, `shelf-${i}`)
    shelf.position.set(Math.sin(a) * 1.75, 1.38, -0.35 - Math.cos(a) * 0.75)
    shelf.rotation.y = a * 0.85
    k.box(k.mats.wood, [1.32, 2.25, 0.42], [0, 0, 0], shelf)
    for (let row = 0; row < 4; row++) {
      k.box(row % 2 ? k.mats.parchment : k.mats.roof, [1.08, 0.24, 0.34], [0, -0.72 + row * 0.5, 0.1], shelf)
    }
  }
  // Ladder leaning on shelf
  k.cyl(k.mats.brass, 0.035, 0.035, 2.15, 6, [-0.55, 1.25, -0.45], undefined, [-0.24, 0.2, 0])
  k.cyl(k.mats.brass, 0.035, 0.035, 2.15, 6, [-0.15, 1.25, -0.45], undefined, [-0.24, 0.2, 0])
  // Reading table + open tome + warm desk lamp
  k.box(k.mats.wood, [1.5, 0.1, 0.78], [0.15, 0.86, 0.15])
  k.box(k.mats.parchment, [0.58, 0.08, 0.42], [0.05, 0.96, 0.18], undefined, [0, 0.12, 0])
  k.sphere(k.mats.glowWarm, 0.16, 10, [0.65, 1.18, 0.1])
  // Arcane autumn tree accents
  const ag = k.arcaneOnly()
  k.sphere(k.mats.roof, 0.85, 10, [-2.25, 2.35, -0.65], ag, [1.1, 0.78, 0.95])
  k.sphere(k.mats.gold, 0.65, 10, [2.25, 2.25, -0.75], ag, [1.0, 0.72, 0.9])
  return {update() {}}
}

function buildTelemetry(THREE, k) {
  // Twin copper boilers / Tesla spires + spinning flywheel + 3 live GPU pressure gauges + steam puffs
  const needles = []
  const steam = []
  const ag = k.arcaneOnly()
  const coilL = k.cyl(k.mats.iron, 0.18, 0.34, 2.25, 10, [-1.45, 1.38, -0.55], ag)
  const coilR = k.cyl(k.mats.iron, 0.18, 0.34, 2.25, 10, [1.45, 1.38, -0.55], ag)
  k.torus(k.mats.glowCool, 0.42, 0.055, 18, [-1.45, 2.45, -0.55], ag, [Math.PI / 2, 0, 0])
  k.torus(k.mats.glowCool, 0.42, 0.055, 18, [1.45, 2.45, -0.55], ag, [Math.PI / 2, 0, 0])
  const arcL = k.sphere(k.mats.glowCool, 0.24, 10, [-1.45, 2.65, -0.55], ag)
  const arcR = k.sphere(k.mats.glowCool, 0.24, 10, [1.45, 2.65, -0.55], ag)

  const sg = k.steampunkOnly()
  for (const sx of [-1.05, 0.45]) {
    k.cyl(k.mats.roof, 0.66, 0.66, 1.95, 16, [sx, 1.24, -0.68], sg)
    k.sphere(k.mats.roof, 0.66, 12, [sx, 2.2, -0.68], sg, [1, 0.52, 1])
    k.box(k.mats.glowForge, [0.42, 0.36, 0.08], [sx, 0.65, -0.02], sg)
    k.cyl(k.mats.iron, 0.18, 0.22, 1.45, 10, [sx, 2.95, -0.95], sg)
  }

  // Shared flywheel & 3 live pressure gauges
  const flywheel = k.torus(k.mats.brass, 0.85, 0.12, 24, [1.65, 1.15, -0.15])
  for (let i = 0; i < 3; i++) {
    const gx = -1.25 + i * 0.92
    k.cyl(k.mats.brass, 0.36, 0.36, 0.1, 16, [gx, 1.85, 0.18], undefined, [Math.PI / 2, 0, 0])
    k.cyl(k.mats.parchment, 0.3, 0.3, 0.12, 16, [gx, 1.85, 0.19], undefined, [Math.PI / 2, 0, 0])
    const needle = k.group(undefined, `gauge-needle-${i}`)
    needle.position.set(gx, 1.85, 0.27)
    needle.rotation.z = 1.9
    needle.visible = false
    k.box(k.mats.iron, [0.045, 0.24, 0.03], [0, 0.1, 0], needle)
    needles.push(needle)
  }
  for (let i = 0; i < 6; i++) {
    const puff = k.sphere(k.mats.parchment, 0.2 + (i % 3) * 0.08, 8, [i % 2 ? 0.45 : -1.05, 3.6 + i * 0.28, -0.95], sg)
    puff.name = `steam-puff-${i}`
    steam.push(puff)
  }

  let surge = 0
  return {
    trigger() { surge = 1.8 },
    update(dt, t, state) {
      surge = Math.max(0, surge - dt * 0.85)
      const g = state.telemetry?.gpu
      const load = Number.isFinite(g?.load_pct) ? Math.min(1, Math.max(0, g.load_pct / 100)) : null
      const vram = Number.isFinite(g?.vram_total_gb) && g.vram_total_gb > 0 && Number.isFinite(g?.vram_used_gb)
        ? Math.min(1, Math.max(0, g.vram_used_gb / g.vram_total_gb))
        : null
      const temp = Number.isFinite(g?.temp_c) ? Math.min(1, Math.max(0, (g.temp_c - 30) / 60)) : null
      const metrics = [load, vram, temp]
      needles.forEach((n, i) => {
        const value = metrics[i]
        if (value === null) {
          n.visible = false
          n.rotation.z = 1.9
          return
        }
        n.visible = true
        const targetAngle = (0.5 - value) * 3.8
        n.rotation.z += (targetAngle - n.rotation.z) * Math.min(1, dt * 5)
      })
      const loadEff = load ?? 0
      const vramEff = vram ?? 0
      const spin = 0.7 + loadEff * 2.4 + surge * 2.0
      flywheel.rotation.z -= dt * spin
      const pulse = 0.85 + Math.sin(t * (3 + loadEff * 8)) * 0.22 + surge * 0.5
      arcL.scale.setScalar(pulse)
      arcR.scale.setScalar(pulse)
      coilL.rotation.y += dt * 0.15
      coilR.rotation.y -= dt * 0.15
      steam.forEach((p, i) => {
        const ph = (t * (0.35 + vramEff * 0.45 + surge * 0.5) + i * 0.17) % 1
        p.position.y = 3.55 + ph * 2.2
        p.scale.setScalar(0.55 + ph * 1.15)
      })
    },
  }
}

function buildSecurity(THREE, k) {
  // Ice crystal fortress (Arcane) vs ironclad bastion (Steampunk) + animated circular vault door
  const ag = k.arcaneOnly()
  for (const [x, h] of [[-1.7, 2.75], [-0.95, 2.1], [0.95, 2.1], [1.7, 2.75]]) {
    k.cone(k.mats.ice, 0.52, h, 6, [x, h / 2 + 0.24, -1.05], ag)
  }
  const wardRing = k.torus(k.mats.glowWard, 1.55, 0.055, 28, [0, 1.55, -0.15], ag)

  const sg = k.steampunkOnly()
  k.box(k.mats.stone, [3.6, 2.25, 1.15], [0, 1.35, -1.15], sg)
  for (let i = -3; i <= 3; i++) {
    if (i % 2 === 0) k.box(k.mats.iron, [0.45, 0.36, 0.32], [i * 0.48, 2.65, -0.65], sg)
  }
  k.sphere(k.mats.glowWarm, 0.16, 8, [-1.55, 2.1, -0.35], sg)
  k.sphere(k.mats.glowWarm, 0.16, 8, [1.55, 2.1, -0.35], sg)

  // Massive animated circular vault door + locking wheel (shared)
  const hinge = k.group(undefined, 'vault-hinge')
  hinge.position.set(-0.92, 1.48, -0.32)
  k.cyl(k.mats.iron, 0.96, 0.96, 0.22, 22, [0.92, 0, 0], hinge, [Math.PI / 2, 0, 0])
  k.torus(k.mats.brass, 0.98, 0.08, 24, [0.92, 0, 0.06], hinge)
  const wheel = k.group(hinge, 'vault-wheel')
  wheel.position.set(0.92, 0, 0.18)
  k.torus(k.mats.gold, 0.38, 0.045, 18, [0, 0, 0], wheel)
  k.box(k.mats.gold, [0.76, 0.06, 0.06], [0, 0, 0], wheel)
  k.box(k.mats.gold, [0.06, 0.76, 0.06], [0, 0, 0], wheel)
  k.sphere(k.mats.glowWard, 0.28, 12, [0, 1.48, -0.58])

  let open = false
  let openAmt = 0
  return {
    trigger() { open = !open },
    update(dt, t) {
      const target = open ? 1 : 0
      openAmt += (target - openAmt) * Math.min(1, dt * 3.5)
      hinge.rotation.y = -openAmt * 1.15
      wheel.rotation.z = openAmt * TAU
      wardRing.rotation.z = t * 0.28
    },
  }
}

function buildArcade(THREE, k) {
  // Colosseum board game + tumbling dice (Arcane) vs clockwork carnival + Ferris wheel + carousel (Steampunk)
  const ag = k.arcaneOnly()
  k.torus(k.mats.stone, 1.45, 0.38, 16, [-0.95, 1.0, -1.0], ag, [Math.PI / 2, 0, 0])
  k.cyl(k.mats.stone, 1.38, 1.45, 1.15, 16, [-0.95, 0.85, -1.0], ag)
  k.cone(k.mats.parchment, 0.26, 2.15, 4, [1.55, 1.3, -0.85], ag)
  const dice = k.box(k.mats.parchment, [0.66, 0.66, 0.66], [0.85, 0.72, 0.25], ag, [0.3, 0.6, 0.2])
  for (let i = 0; i < 6; i++) {
    k.box(i % 2 ? k.mats.gold : k.mats.roof, [0.42, 0.08, 0.42], [-0.4 + (i % 3) * 0.55, 0.3, 0.1 + Math.floor(i / 3) * 0.55], ag)
  }

  const sg = k.steampunkOnly()
  const wheel = k.group(sg, 'ferris-wheel')
  wheel.position.set(1.25, 2.05, -0.85)
  k.torus(k.mats.gold, 1.25, 0.06, 24, [0, 0, 0], wheel)
  for (let i = 0; i < 6; i++) {
    const a = (i / 6) * TAU
    k.box(k.mats.brass, [0.05, 2.46, 0.05], [0, 0, 0], wheel, [0, 0, a])
    k.box(i % 2 ? k.mats.roof : k.mats.glowWarm, [0.28, 0.28, 0.24], [Math.cos(a) * 1.25, Math.sin(a) * 1.25, 0], wheel)
  }
  const carousel = k.group(sg, 'carousel')
  carousel.position.set(-1.15, 0.28, -0.35)
  k.cyl(k.mats.brass, 0.95, 1.05, 0.18, 16, [0, 0.1, 0], carousel)
  k.cone(k.mats.roof, 1.06, 0.95, 12, [0, 1.68, 0], carousel)
  k.cyl(k.mats.gold, 0.08, 0.08, 1.35, 8, [0, 0.85, 0], carousel)
  for (let i = 0; i < 4; i++) {
    const a = (i / 4) * TAU
    k.sphere(k.mats.parchment, 0.14, 8, [Math.cos(a) * 0.72, 0.75, Math.sin(a) * 0.72], carousel)
  }

  let spinBoost = 0
  return {
    trigger() { spinBoost = 2.5 },
    update(dt, t) {
      spinBoost = Math.max(0, spinBoost - dt * 0.8)
      const s = 1 + spinBoost * 3
      wheel.rotation.z += dt * 0.35 * s
      carousel.rotation.y += dt * 0.65 * s
      dice.rotation.y += dt * (0.45 + spinBoost * 4)
      dice.rotation.x += dt * spinBoost * 3.5
      dice.position.y = 0.72 + Math.abs(Math.sin(t * 2)) * 0.08 + spinBoost * 0.2
    },
  }
}

function buildSound(THREE, k) {
  // Waterfall basin + amphitheater steps + golden harp / bronze bells (Arcane) vs pipe organ / gramophones (Steampunk) + waterwheel
  k.box(k.mats.water, [1.5, 2.35, 0.18], [-0.25, 1.25, -1.2])
  k.cyl(k.mats.water, 1.55, 1.55, 0.12, 20, [-0.25, 0.28, -0.35])
  for (let i = 0; i < 3; i++) {
    k.torus(k.mats.stone, 1.85 + i * 0.32, 0.12, 14, [-0.25, 0.38 + i * 0.22, -0.2], undefined, [Math.PI / 2, 0, 0])
  }

  const ag = k.arcaneOnly()
  // Golden harp
  const harpCol = k.cyl(k.mats.gold, 0.07, 0.1, 2.2, 8, [1.45, 1.35, -0.1], ag)
  harpCol.name = 'harp-column'
  k.torus(k.mats.gold, 0.72, 0.07, 16, [1.0, 1.55, -0.1], ag, [0, 0, -0.45])
  for (let i = 0; i < 5; i++) {
    k.cyl(k.mats.glowNature, 0.015, 0.015, 1.25 - i * 0.14, 6, [0.92 + i * 0.11, 1.28, -0.1], ag)
  }
  // Bronze bells arch
  for (let i = 0; i < 3; i++) {
    k.cone(k.mats.brass, 0.22, 0.38, 10, [-2.1 + i * 0.55, 1.85, -0.35], ag)
  }

  const sg = k.steampunkOnly()
  // Towering pipe organ
  for (let i = 0; i < 7; i++) {
    const h = 1.15 + Math.abs(3 - i) * 0.25
    k.cyl(k.mats.brass, 0.09, 0.1, h, 8, [-1.65 + i * 0.24, 0.35 + h / 2, -0.82], sg)
  }
  // Twin brass gramophones
  k.cone(k.mats.gold, 0.42, 0.56, 12, [1.55, 1.45, 0.05], sg, [0.25, -0.4, -0.9])
  k.box(k.mats.wood, [0.58, 0.42, 0.52], [1.55, 0.52, 0.05], sg)

  // Shared spinning waterwheel
  const wheel = k.group(undefined, 'waterwheel')
  wheel.position.set(-1.38, 1.05, 0.35)
  k.torus(k.mats.wood, 0.78, 0.09, 18, [0, 0, 0], wheel, [0, Math.PI / 2, 0])
  for (let i = 0; i < 8; i++) {
    const a = (i / 8) * TAU
    k.box(k.mats.brass, [0.26, 0.07, 1.5], [0, 0, 0], wheel, [a, 0, 0])
  }

  let chime = 0
  return {
    trigger() { chime = 2.0 },
    update(dt, _t) {
      chime = Math.max(0, chime - dt * 0.85)
      wheel.rotation.x += dt * (0.95 + chime * 2.2)
    },
  }
}

function buildComms(THREE, k) {
  // Coastal harbor dock + tall lighthouse with sweeping light beam + doves (Arcane) / moored airship (Steampunk)
  k.box(k.mats.wood, [3.6, 0.22, 1.4], [-0.45, 0.34, 0.45])
  // Tall lighthouse
  k.cyl(k.mats.stone, 0.44, 0.66, 2.85, 14, [1.75, 1.65, -0.45])
  k.cyl(k.mats.glass, 0.42, 0.42, 0.56, 12, [1.75, 3.3, -0.45])
  k.cone(k.mats.roof, 0.6, 0.62, 12, [1.75, 3.88, -0.45])
  const beacon = k.group(undefined, 'lighthouse-beam')
  beacon.position.set(1.75, 3.3, -0.45)
  const beamMat = k.trackMat(new THREE.MeshBasicMaterial({color: '#ffe8a8', transparent: true, opacity: 0.22, depthWrite: false, side: THREE.DoubleSide}))
  const beam = new THREE.Mesh(k.trackGeo(new THREE.ConeGeometry(1.1, 4.6, 12, 1, true)), beamMat)
  beam.rotation.z = -Math.PI / 2
  beam.position.x = 2.3
  beacon.add(beam)
  k.sphere(k.mats.glowWarm, 0.24, 10, [0, 0, 0], beacon)

  // Arcane carrier doves
  const ag = k.arcaneOnly()
  const doves = []
  for (let i = 0; i < 3; i++) {
    const dove = k.oct(k.mats.parchment, 0.16, [-1.2 + i * 0.85, 2.4 + i * 0.28, -0.25], ag, [1.6, 0.45, 0.85])
    doves.push(dove)
  }

  // Steampunk moored airship & telegraph tower
  const sg = k.steampunkOnly()
  const ship = k.group(sg, 'moored-airship')
  ship.position.set(-1.3, 2.85, -0.35)
  k.sphere(k.mats.parchment, 0.58, 14, [0, 0, 0], ship, [1.95, 0.72, 0.72])
  k.box(k.mats.wood, [0.72, 0.26, 0.3], [0, -0.62, 0], ship)
  k.cyl(k.mats.iron, 0.04, 0.1, 1.85, 8, [-1.55, 1.15, -0.55], sg)

  let flash = 0
  return {
    trigger() { flash = 2.2 },
    update(dt, t) {
      flash = Math.max(0, flash - dt * 0.85)
      beacon.rotation.y += dt * (0.65 + flash * 1.6)
      beamMat.opacity = 0.2 + flash * 0.18
      doves.forEach((d, i) => {
        const a = t * 0.85 + i * 2.1
        d.position.set(Math.cos(a) * 1.55, 2.55 + Math.sin(a * 2) * 0.24, Math.sin(a) * 0.9 - 0.15)
        d.rotation.y = -a
      })
      ship.position.y = 2.85 + Math.sin(t * 0.95) * 0.16
    },
  }
}

function buildBackup(THREE, k) {
  // Triple stone catacomb arches (Arcane) vs riveted safe-deposit vaults (Steampunk); shared hourglass
  const ag = k.arcaneOnly()
  for (let i = -1; i <= 1; i++) {
    k.box(k.mats.stone, [0.95, 1.85, 0.42], [i * 1.15, 1.18, -0.78], ag)
    k.box(k.mats.iron, [0.58, 1.28, 0.12], [i * 1.15, 0.92, -0.52], ag)
    k.sphere(k.mats.glowWard, 0.12, 8, [i * 1.15, 1.15, -0.44], ag)
  }
  const glass = k.group(undefined, 'hourglass')
  glass.position.set(0, 1.18, 0.25)
  k.cone(k.mats.glowCool, 0.28, 0.48, 8, [0, -0.24, 0], glass)
  k.cone(k.mats.glowCool, 0.28, 0.48, 8, [0, 0.24, 0], glass, [Math.PI, 0, 0])

  // Golden Scale of Ma'at flanking the vault
  k.cyl(k.mats.gold, 0.04, 0.06, 1.15, 6, [-1.45, 0.82, 0.22])
  const scaleBeam = k.box(k.mats.gold, [0.76, 0.045, 0.045], [-1.45, 1.38, 0.22])
  k.sphere(k.mats.glowWarm, 0.1, 6, [-1.8, 1.18, 0.22])
  k.sphere(k.mats.glowWarm, 0.1, 6, [-1.1, 1.18, 0.22])

  const sg = k.steampunkOnly()
  for (let i = -1; i <= 1; i++) {
    k.box(k.mats.iron, [0.92, 1.92, 0.65], [i * 1.12, 1.2, -0.72], sg)
    k.torus(k.mats.brass, 0.24, 0.04, 14, [i * 1.12, 1.25, -0.36], sg)
  }

  let flip = 0
  return {
    trigger() { flip = Math.PI },
    update(dt, t) {
      if (flip > 0.01) {
        const step = Math.min(flip, dt * 4.2)
        glass.rotation.z += step
        flip -= step
      }
      scaleBeam.rotation.z = Math.sin(t * 0.9) * 0.06
    },
  }
}

function buildKernel(THREE, k) {
  // Taproot crystal portal (Arcane) vs massive steam furnace & interlocking gears (Steampunk)
  const ag = k.arcaneOnly()
  k.torus(k.mats.stone, 1.65, 0.24, 24, [0, 1.75, -0.45], ag)
  const core = k.oct(k.mats.glowCrown, 0.68, [0, 1.75, -0.35], ag, [0.85, 1.32, 0.85])
  for (let i = -2; i <= 2; i++) {
    if (i === 0) continue
    k.oct(k.mats.crystal, 0.24, [i * 0.68, 0.72, 0.05], ag, [0.7, 1.8, 0.7])
  }

  const sg = k.steampunkOnly()
  k.cyl(k.mats.roof, 0.95, 1.05, 2.25, 16, [0, 1.35, -0.52], sg)
  k.box(k.mats.glowForge, [0.88, 0.62, 0.14], [0, 0.92, 0.48], sg)
  const g1 = k.torus(k.mats.brass, 0.86, 0.12, 20, [-1.45, 1.35, -0.42], sg)
  const g2 = k.torus(k.mats.iron, 0.82, 0.12, 20, [1.45, 1.35, -0.42], sg)

  let pulse = 0
  return {
    trigger() { pulse = 1.6 },
    update(dt, t) {
      pulse = Math.max(0, pulse - dt * 0.85)
      const s = 1 + pulse * 0.25 + Math.sin(t * 2.4) * 0.05
      core.rotation.y += dt * (0.9 + pulse * 2.5)
      core.scale.set(0.85 * s, 1.32 * s, 0.85 * s)
      g1.rotation.z += dt * (0.6 + pulse * 2.2)
      g2.rotation.z -= dt * (0.65 + pulse * 2.2)
    },
  }
}

function buildTerminal(THREE, k) {
  // Volcanic lava forge + anvil + animated striking hammer
  k.box(k.mats.lava, [1.95, 0.1, 0.92], [-1.05, 0.28, 0.18])
  k.box(k.mats.lava, [0.72, 2.05, 0.16], [0.15, 1.25, -1.05])
  k.box(k.mats.stone, [1.55, 1.5, 0.92], [1.25, 0.98, -0.82])
  k.box(k.mats.glowForge, [0.92, 0.68, 0.14], [1.25, 0.95, -0.32])

  // Anvil + quench trough + animated hammer
  k.box(k.mats.iron, [0.92, 0.45, 0.48], [0.1, 0.56, 0.28])
  k.box(k.mats.iron, [1.18, 0.22, 0.42], [0.1, 0.86, 0.28])
  k.box(k.mats.iron, [0.68, 0.34, 0.44], [-1.85, 0.42, 0.32])
  k.box(k.mats.water, [0.56, 0.06, 0.32], [-1.85, 0.6, 0.32])
  // Wukong extensible Ruyi Jingu Bang staff (scales strictly from real finite VRAM ratio)
  const ruyiStaff = k.cyl(k.mats.gold, 0.06, 0.06, 1.4, 8, [1.75, 0.96, 0.38])
  ruyiStaff.name = 'ruyi-staff'
  const ruyiGlow = k.torus(k.mats.glowForge, 0.085, 0.02, 10, [1.75, 0.96, 0.38], undefined, [Math.PI / 2, 0, 0])
  ruyiGlow.name = 'ruyi-glow-band'
  ruyiGlow.visible = false
  // Red fulu talisman markers along furnace edge
  k.box(k.mats.glowForge, [0.12, 0.34, 0.04], [1.9, 1.42, -0.32], undefined, [0, 0, 0.08])
  k.box(k.mats.glowForge, [0.12, 0.34, 0.04], [0.62, 1.42, -0.32], undefined, [0, 0, -0.06])
  const hammerPivot = k.group(undefined, 'forge-hammer')
  hammerPivot.position.set(0.75, 1.35, 0.28)
  k.cyl(k.mats.wood, 0.045, 0.05, 0.95, 6, [-0.45, 0, 0], hammerPivot, [0, 0, Math.PI / 2])
  k.box(k.mats.iron, [0.28, 0.42, 0.3], [-0.88, 0, 0], hammerPivot)

  const sparks = []
  for (let i = 0; i < 6; i++) {
    sparks.push(k.oct(k.mats.glowForge, 0.09, [0.1, 1.0, 0.28]))
  }

  let strike = 0
  return {
    trigger() { strike = 1.0 },
    update(dt, t, state = {}) {
      strike = Math.max(0, strike - dt * 1.4)
      hammerPivot.rotation.z = strike > 0 ? Math.sin(strike * Math.PI * 2) * 0.72 : Math.sin(t * 1.1) * 0.08 + 0.3
      const g = state.telemetry?.gpu
      const vramFrac = Number.isFinite(g?.vram_total_gb) && g.vram_total_gb > 0 && Number.isFinite(g?.vram_used_gb)
        ? Math.min(1, Math.max(0, g.vram_used_gb / g.vram_total_gb))
        : null
      const staffScale = vramFrac === null ? 1.0 : 0.75 + vramFrac * 0.95
      ruyiStaff.scale.y += (staffScale - ruyiStaff.scale.y) * Math.min(1, dt * 4)
      ruyiStaff.position.y = 0.26 + 0.7 * ruyiStaff.scale.y
      ruyiGlow.visible = vramFrac !== null
      ruyiGlow.position.y = ruyiStaff.position.y
      sparks.forEach((s, i) => {
        const active = strike > 0.05
        s.visible = active
        if (!active) return
        const p = 1 - strike
        const a = (i / sparks.length) * TAU
        s.position.set(0.1 + Math.cos(a) * p * 1.15, 0.95 + Math.sin(p * Math.PI) * 1.1, 0.28 + Math.sin(a) * p * 0.75)
      })
    },
  }
}

const BUILDERS = Object.freeze({
  hive_ai: buildHiveAi,
  file_system: buildFileSystem,
  creative: buildCreative,
  browser: buildBrowser,
  notes: buildNotes,
  telemetry: buildTelemetry,
  security: buildSecurity,
  arcade: buildArcade,
  sound: buildSound,
  comms: buildComms,
  backup: buildBackup,
  kernel: buildKernel,
  terminal: buildTerminal,
})

export function buildZoneDioramaPlatform(THREE, zone, mats, {lean = false} = {}) {
  const group = new THREE.Group()
  group.name = `zone_${zone.id}`
  group.position.set(zone.pos[0], zone.pos[1], zone.pos[2])

  const k = makeZoneKit(THREE, group, mats, lean)
  buildDeck(THREE, k, zone)

  // Sculpted 180-degree perimeter architectural shell matching Unified Spec silhouettes
  if (zone.shellStyle) {
    buildPerimeterShell(THREE, k, {
      style: zone.shellStyle,
      radius: zone.radius * 0.96,
      height: zone.id === 'hive_ai' ? 2.15 : 1.95,
      arc: Math.PI * 0.92,
      lowRail: true,
      parent: group,
    })
  }

  // Distinct animated Cultural Entrance Threshold flanking the deck edge
  const side = zone.pos[0] >= 0 ? 1 : -1
  const entrance = zone.entranceId
    ? buildCulturalEntrance(THREE, k, {
        entranceId: zone.entranceId,
        pos: [side * (zone.radius * 0.72), 0.24, 0.35],
        rotY: -side * 0.42,
        scale: 0.62,
        parent: group,
      })
    : null

  // CharacterDiorama curved backplate displaying this zone's primary god's real *_scenes.jpg art
  const initialAccent = zone.lighting[mats.theme] ?? zone.lighting.arcane
  const diorama = createCharacterDiorama(THREE, {
    godId: zone.primaryGod,
    sceneIndex: zone.defaultScene,
    radius: zone.diorama.radius,
    height: zone.diorama.height,
    accent: initialAccent,
    frameMaterial: mats.brass,
    lean,
    includeLight: false, // keep Level 0 light count strictly constant
    title: zone.name,
    subtitle: zone.subtitle,
  })
  diorama.group.position.set(zone.diorama.offset[0], zone.diorama.offset[1], zone.diorama.offset[2])
  group.add(diorama.group)

  // Zone hero 3D landmarks
  const handler = (BUILDERS[zone.id] ?? (() => ({update() {}})))(THREE, k)

  // Selection rings (hover + active)
  const hoverRingMat = k.trackMat(new THREE.MeshBasicMaterial({color: initialAccent, transparent: true, opacity: 0.0}))
  const hoverRing = k.makeMesh(k.trackGeo(new THREE.TorusGeometry(zone.radius + 0.14, 0.065, 6, 36)), hoverRingMat, group, [0, 0.28, 0], [Math.PI / 2, 0, 0])
  hoverRing.castShadow = false
  hoverRing.receiveShadow = false

  // Generous invisible raycast hit volume for clicking the zone platform itself
  const hitMesh = new THREE.Mesh(
    k.trackGeo(new THREE.CylinderGeometry(zone.radius + 0.15, zone.radius + 0.15, 2.8, 12)),
    k.trackMat(new THREE.MeshBasicMaterial({visible: false})),
  )
  hitMesh.position.y = 1.25
  hitMesh.userData.zone = zone.id
  group.add(hitMesh)

  let pulse = 0
  let hovered = false
  let active = false
  let disposed = false

  k.setTheme(mats.theme)

  return {
    id: zone.id,
    group,
    diorama,
    hitMesh,
    hoverRing,
    setHovered(on) { hovered = Boolean(on) },
    setActive(on) { active = Boolean(on) },
    trigger(action) {
      if (disposed) return
      pulse = 1.0
      entrance?.trigger()
      if (action === 'cycle_canvas') {
        const info = diorama.getInfo()
        diorama.setScene((info.sceneIndex % info.total) + 1)
      }
      handler.trigger?.(action)
    },
    setTheme(themeId) {
      if (disposed) return
      const clean = normalizeTheme(themeId)
      k.setTheme(clean)
      const accent = zone.lighting[clean] ?? zone.lighting.arcane
      diorama.setAccent(accent)
      hoverRingMat.color.set(accent)
    },
    update(dt, time, state = {}) {
      if (disposed) return
      const wantOpacity = active ? 0.92 : hovered ? 0.62 : 0.0
      hoverRingMat.opacity += (wantOpacity - hoverRingMat.opacity) * Math.min(1, dt * 8)
      if (state.frozen) return
      pulse = Math.max(0, pulse - dt * 0.95)
      entrance?.update(dt, time, {frozen: false, active: active || pulse > 0.05})
      handler.update?.(dt, time, {...state, pulse})
    },
    dispose() {
      if (disposed) return
      disposed = true
      diorama.dispose()
      k.dispose()
    },
  }
}
