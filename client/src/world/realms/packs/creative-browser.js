// Level 1 Per-God 3D Room Pack — Creative Atelier, Browser Observatory & Sound Amphitheater.
// Exports CREATIVE_BROWSER_ROOMS = Object.freeze({golem, daedalus, loki, merlin, thoth, apollo}).
//
// Strict clearance contract (verified by validateGodRealmRoom):
// - Primary sanctuary props: r in [1.15, 2.30], z <= -0.65 (above y = 0.12).
// - Secondary flank props: r >= 6.45 (clear of 2.45 < r < 6.25 job slab corridor), z <= 0.6.
// - Zero lights, zero untracked geometries/materials, dual-theme arcaneOnly / steampunkOnly subtrees.
import {createGodRealmRoom} from '../formula.js'

const TAU = Math.PI * 2

function clampStep(dt) {
  return Number.isFinite(dt) && dt > 0 ? Math.min(0.2, dt) : 0
}

// ---------------------------------------------------------------------------
// 1. GOLEM — Prague Clay Guild · Sculptor Clay Atelier (creative)
//    Primary: Revolving potter wheel & brass calipers.
//    Secondary: Carved stone plinth maquettes.
// ---------------------------------------------------------------------------
function buildGolemProps(_THREE, k, {accentMat}) {
  const m = k.mats
  const root = k.group(undefined, 'props-golem')

  // Primary sanctuary prop: potter wheel + calipers at [1.12, 0, -1.26] (off-center for yaw=0 visibility)
  const wheelStation = k.group(root, 'golem-potter-wheel')
  wheelStation.position.set(1.12, 0, -1.26)
  wheelStation.rotation.y = -0.25

  // Stepped guild plinth & wheel column
  k.cyl(m.stone, 0.42, 0.48, 0.14, 12, [0, 0.07, 0], wheelStation)
  k.cyl(m.wood, 0.32, 0.36, 0.12, 12, [0, 0.2, 0], wheelStation)
  k.cyl(m.iron, 0.06, 0.07, 0.62, 8, [0, 0.56, 0], wheelStation)
  // Lower flywheel
  const flywheel = k.group(wheelStation, 'golem-flywheel')
  flywheel.position.set(0, 0.34, 0)
  k.cyl(m.stone, 0.36, 0.36, 0.07, 14, [0, 0, 0], flywheel)
  k.torus(m.brass, 0.36, 0.025, 14, [0, 0, 0], flywheel, [Math.PI / 2, 0, 0])

  // Splash pan & revolving wheelhead carrying sculpted clay vessel/bust
  k.torus(m.wood, 0.38, 0.045, 14, [0, 0.84, 0], wheelStation, [Math.PI / 2, 0, 0])
  const wheelHead = k.group(wheelStation, 'golem-wheel-head')
  wheelHead.position.set(0, 0.87, 0)
  k.cyl(m.brass, 0.33, 0.33, 0.05, 16, [0, 0, 0], wheelHead)
  // Sculpted wet-clay amphora / golem torso maquette on turntable
  k.cyl(m.parchment, 0.11, 0.16, 0.16, 12, [0, 0.1, 0], wheelHead)
  k.sphere(m.parchment, 0.18, 12, [0, 0.28, 0], wheelHead, [1.0, 1.15, 1.0])
  k.cyl(m.parchment, 0.1, 0.12, 0.14, 10, [0, 0.46, 0], wheelHead)
  k.torus(m.roof, 0.11, 0.024, 12, [0, 0.53, 0], wheelHead, [Math.PI / 2, 0, 0])

  // Caliper measurement frame mounted on the left edge of the wheel station
  const caliperRig = k.group(wheelStation, 'golem-calipers')
  caliperRig.position.set(-0.36, 0.92, 0.04)
  k.cyl(m.brass, 0.025, 0.032, 0.62, 8, [0, 0.15, 0], caliperRig)
  const caliperPivot = k.group(caliperRig, 'golem-caliper-arms')
  caliperPivot.position.set(0.06, 0.44, 0)
  const jawTop = k.arch(m.gold, 0.22, 0.018, 12, [0.16, 0, 0], caliperPivot, [0, 0, -Math.PI * 0.15], Math.PI * 0.72)
  const jawBot = k.arch(m.gold, 0.22, 0.018, 12, [0.16, -0.02, 0], caliperPivot, [Math.PI, 0, Math.PI * 0.15], Math.PI * 0.72)

  // Theme-exclusive primary trims
  const wheelArcane = k.arcaneOnly(wheelStation)
  // Prague guild clay-rune tablet + hovering sculpt-ember
  k.box(m.stone, [0.24, 0.34, 0.05], [0.34, 1.06, -0.14], wheelArcane, [0, -0.45, 0])
  k.box(accentMat, [0.14, 0.05, 0.06], [0.34, 1.12, -0.14], wheelArcane, [0, -0.45, 0])
  const runeShard = k.oct(m.glowWarm, 0.08, [0, 1.66, 0], wheelArcane, [0.75, 1.25, 0.75])
  k.torus(m.gold, 0.22, 0.014, 14, [0, 1.66, 0], wheelArcane, [Math.PI / 2, 0, 0])

  const wheelSteampunk = k.steampunkOnly(wheelStation)
  // Clockwork drive gear, tension belt pulley & micrometer dial
  const driveGear = k.group(wheelSteampunk, 'golem-drive-gear')
  driveGear.position.set(0.32, 0.56, 0)
  k.cyl(m.brass, 0.14, 0.14, 0.04, 10, [0, 0, 0], driveGear, [Math.PI / 2, 0, 0])
  k.torus(m.iron, 0.15, 0.02, 10, [0, 0, 0], driveGear)
  k.cyl(m.iron, 0.025, 0.025, 0.34, 6, [0.22, 0.68, -0.14], wheelSteampunk, [0, 0, 0.42])
  k.cyl(m.brass, 0.09, 0.09, 0.04, 10, [0.36, 0.88, 0.12], wheelSteampunk, [Math.PI / 2, 0, 0])
  k.sphere(m.glowWarm, 0.045, 8, [0.36, 0.88, 0.15], wheelSteampunk)

  // Secondary flank props: carved stone plinth maquettes (r >= 6.45, z <= 0.6)
  const maquettes = []
  const plinthSpecs = [
    {pos: [-7.05, 0, -0.85], rotY: 0.48, kind: 'bust'},
    {pos: [7.05, 0, -0.85], rotY: -0.48, kind: 'poly'},
    {pos: [5.75, 0, -4.45], rotY: -0.82, kind: 'golem'},
  ]
  for (let i = 0; i < plinthSpecs.length; i++) {
    const spec = plinthSpecs[i]
    const g = k.group(root, `golem-plinth-${i}`)
    g.position.set(spec.pos[0], spec.pos[1], spec.pos[2])
    g.rotation.y = spec.rotY

    // Fluted carved stone pedestal
    k.box(m.stone, [0.76, 0.18, 0.76], [0, 0.09, 0], g)
    k.cyl(m.stone, 0.28, 0.34, 1.05, 8, [0, 0.7, 0], g)
    k.box(m.stone, [0.72, 0.14, 0.72], [0, 1.29, 0], g)

    const turntable = k.group(g, `golem-maquette-${spec.kind}`)
    turntable.position.set(0, 1.38, 0)
    k.cyl(m.brass, 0.28, 0.28, 0.04, 12, [0, 0.02, 0], turntable)

    if (spec.kind === 'bust') {
      k.cyl(m.parchment, 0.14, 0.18, 0.34, 10, [0, 0.21, 0], turntable)
      k.sphere(m.parchment, 0.14, 10, [0, 0.48, 0], turntable, [0.9, 1.15, 0.95])
      k.torus(m.gold, 0.16, 0.018, 10, [0, 0.35, 0], turntable, [Math.PI / 2, 0, 0])
    } else if (spec.kind === 'poly') {
      k.cyl(m.stone, 0.06, 0.12, 0.2, 6, [0, 0.14, 0], turntable)
      k.oct(m.parchment, 0.22, [0, 0.42, 0], turntable, [1, 1.2, 1])
    } else {
      // Miniature clay golem figurine maquette
      k.box(m.parchment, [0.28, 0.3, 0.18], [0, 0.24, 0], turntable)
      k.box(m.parchment, [0.16, 0.16, 0.16], [0, 0.49, 0], turntable)
      k.box(m.roof, [0.09, 0.24, 0.09], [-0.2, 0.24, 0], turntable)
      k.box(m.roof, [0.09, 0.24, 0.09], [0.2, 0.24, 0], turntable)
    }
    maquettes.push(turntable)

    const pArc = k.arcaneOnly(g)
    k.oct(m.glowWarm, 0.065, [0, 2.08, 0], pArc, [0.7, 1.3, 0.7])
    k.torus(accentMat, 0.34, 0.016, 10, [0, 1.36, 0], pArc, [Math.PI / 2, 0, 0])

    const pStm = k.steampunkOnly(g)
    // Brass pantograph clamp arm & workshop globe lamp
    k.cyl(m.iron, 0.025, 0.025, 0.76, 6, [-0.32, 1.66, -0.22], pStm)
    k.box(m.brass, [0.34, 0.04, 0.04], [-0.15, 2.02, -0.22], pStm)
    k.sphere(m.glowWarm, 0.065, 8, [0.04, 2.02, -0.22], pStm)
  }

  let pulse = 0
  return {
    trigger() {
      pulse = 1.0
    },
    update(dt, time, state) {
      const step = clampStep(dt)
      pulse = Math.max(0, pulse - step * 0.9)
      const ix = state?.interaction
      const speed = 0.75 + (ix?.workIntensity ?? 0) * 2.2 + pulse * 3.0
      wheelHead.rotation.y += step * speed
      flywheel.rotation.y += step * speed * 1.4
      driveGear.rotation.z -= step * speed * 1.8

      const focus = ix?.focusWeight ?? 0
      const sweep = Math.sin(time * 1.6) * 0.08 + focus * 0.26 + pulse * 0.22
      jawTop.rotation.z = -Math.PI * 0.15 + sweep
      jawBot.rotation.z = Math.PI * 0.15 - sweep
      caliperPivot.rotation.y = Math.sin(time * 0.8) * 0.14 + focus * 0.28

      runeShard.position.y = 1.66 + Math.sin(time * 2.1) * 0.05
      runeShard.rotation.y = time * 1.1
      for (let i = 0; i < maquettes.length; i++) {
        maquettes[i].rotation.y = time * (0.28 + (ix?.workIntensity ?? 0) * 0.4) * (i % 2 ? -1 : 1)
      }
    },
  }
}

// ---------------------------------------------------------------------------
// 2. DAEDALUS — Minoan / Cretan Workshop · Labyrinth Drafting Studio (creative)
//    Primary: Blueprint drafting table & winged mechanical jig.
//    Secondary: Mini brass labyrinth orrery & wing-rib drafting stands.
// ---------------------------------------------------------------------------
function buildDaedalusProps(_THREE, k, {accentMat}) {
  const m = k.mats
  const root = k.group(undefined, 'props-daedalus')

  // Primary sanctuary prop: blueprint drafting table + winged mechanical jig at [-1.10, 0, -1.26]
  const desk = k.group(root, 'daedalus-drafting-table')
  desk.position.set(-1.10, 0, -1.26)
  desk.rotation.y = 0.25

  // Trestle legs & crossbeam (compact footprint: width 0.96, depth 0.56 -> corner r <= 2.10)
  for (const sx of [-0.4, 0.4]) {
    k.box(m.wood, [0.07, 0.88, 0.08], [sx, 0.44, -0.18], desk)
    k.box(m.wood, [0.07, 0.78, 0.08], [sx, 0.39, 0.18], desk)
    k.box(m.brass, [0.06, 0.06, 0.42], [sx, 0.26, 0], desk)
  }
  k.box(m.wood, [0.84, 0.06, 0.07], [0, 0.3, 0], desk)

  // Sloped drafting board & unrolled blueprint parchment
  const board = k.group(desk, 'daedalus-board')
  board.position.set(0, 0.88, 0)
  board.rotation.x = 0.24
  k.box(m.wood, [0.98, 0.055, 0.62], [0, 0, 0], board)
  k.box(m.parchment, [0.84, 0.015, 0.5], [0, 0.036, 0], board)
  // Scroll rollers at top/bottom edge of parchment
  k.cyl(m.brass, 0.025, 0.025, 0.88, 8, [0, 0.052, -0.25], board, [0, 0, Math.PI / 2])
  k.cyl(m.brass, 0.025, 0.025, 0.88, 8, [0, 0.052, 0.25], board, [0, 0, Math.PI / 2])
  // Sliding brass T-square ruler
  const tSquare = k.box(m.gold, [0.86, 0.018, 0.045], [0, 0.055, 0.02], board)

  // Winged mechanical jig mounted on rear center mast
  const jigBase = k.group(desk, 'daedalus-winged-jig')
  jigBase.position.set(0, 1.0, -0.24)
  k.cyl(m.brass, 0.032, 0.045, 0.54, 8, [0, 0.26, 0], jigBase)
  k.sphere(m.gold, 0.07, 10, [0, 0.54, 0], jigBase)

  const wingL = k.group(jigBase, 'daedalus-wing-left')
  const wingR = k.group(jigBase, 'daedalus-wing-right')
  wingL.position.set(-0.06, 0.54, 0)
  wingR.position.set(0.06, 0.54, 0)

  for (const [wg, dir] of [[wingL, -1], [wingR, 1]]) {
    // Primary bronze wing spar
    k.box(m.brass, [0.42, 0.028, 0.028], [dir * 0.21, 0.06, 0], wg, [0, 0, dir * 0.2])
    const wArc = k.arcaneOnly(wg)
    const wStm = k.steampunkOnly(wg)
    for (let f = 0; f < 4; f++) {
      const fx = dir * (0.1 + f * 0.095)
      const flen = 0.24 - f * 0.035
      // Sun-wax parchment feathers (Arcane)
      k.box(m.parchment, [0.055, flen, 0.014], [fx, -flen * 0.35 + f * 0.02, 0], wArc, [0, 0, dir * (0.14 + f * 0.08)])
      // Articulated brass clockwork wing ribs (Steampunk)
      k.box(m.gold, [0.036, flen, 0.018], [fx, -flen * 0.35 + f * 0.02, 0], wStm, [0, 0, dir * (0.14 + f * 0.08)])
    }
  }

  // Theme-exclusive drafting accents
  const deskArc = k.arcaneOnly(desk)
  const blueprintGlyph = k.torus(accentMat, 0.16, 0.014, 14, [0, 1.12, 0.02], deskArc, [Math.PI / 2 - 0.24, 0, 0])
  k.oct(m.glowWarm, 0.05, [0, 1.16, 0.02], deskArc)

  const deskStm = k.steampunkOnly(desk)
  const jigGear = k.torus(m.iron, 0.11, 0.02, 10, [0, 1.54, -0.28], deskStm)
  k.cyl(m.brass, 0.08, 0.08, 0.04, 10, [0, 1.54, -0.28], deskStm, [Math.PI / 2, 0, 0])
  k.box(m.iron, [0.22, 0.03, 0.03], [0.26, 0.98, -0.2], deskStm, [0, 0, 0.55])

  // Secondary flank prop A: Mini brass labyrinth orrery at right flank [7.05, 0, -0.85]
  const orreryBase = k.group(root, 'daedalus-labyrinth-orrery')
  orreryBase.position.set(7.05, 0, -0.85)
  k.cyl(m.stone, 0.44, 0.52, 0.22, 10, [0, 0.11, 0], orreryBase)
  k.cyl(m.brass, 0.14, 0.22, 0.92, 10, [0, 0.68, 0], orreryBase)
  k.cyl(m.wood, 0.48, 0.42, 0.1, 14, [0, 1.18, 0], orreryBase)

  const orreryOuter = k.group(orreryBase, 'orrery-ring-outer')
  orreryOuter.position.set(0, 1.32, 0)
  k.torus(m.brass, 0.44, 0.028, 16, [0, 0, 0], orreryOuter, [Math.PI / 2, 0, 0])
  for (let i = 0; i < 4; i++) {
    const a = (i / 4) * TAU
    k.box(m.gold, [0.04, 0.11, 0.14], [Math.cos(a) * 0.42, 0.05, Math.sin(a) * 0.42], orreryOuter, [0, -a, 0])
  }

  const orreryInner = k.group(orreryBase, 'orrery-ring-inner')
  orreryInner.position.set(0, 1.36, 0)
  k.torus(m.gold, 0.26, 0.024, 14, [0, 0, 0], orreryInner, [Math.PI / 2, 0, 0])
  for (let i = 0; i < 3; i++) {
    const a = (i / 3) * TAU
    k.box(m.brass, [0.035, 0.09, 0.1], [Math.cos(a) * 0.25, 0.04, Math.sin(a) * 0.25], orreryInner, [0, -a, 0])
  }
  const threadCore = k.sphere(m.glowWarm, 0.09, 10, [0, 1.44, 0], orreryBase)
  k.arch(m.brass, 0.46, 0.02, 14, [0, 1.34, 0], orreryBase)

  const orrArc = k.arcaneOnly(orreryBase)
  k.oct(m.crystal, 0.09, [0, 1.94, 0], orrArc, [0.7, 1.3, 0.7])

  const orrStm = k.steampunkOnly(orreryBase)
  k.cyl(m.iron, 0.18, 0.18, 0.05, 10, [0, 1.02, 0], orrStm)
  k.box(m.brass, [0.06, 0.28, 0.06], [0.36, 0.96, 0], orrStm)

  // Secondary flank props B & C: Cretan schematic scroll stand & template rack (opposite entranceSide = 1)
  const sideStands = [
    {pos: [-7.05, 0, -0.85], rotY: 0.45},
    {pos: [-5.75, 0, -4.45], rotY: 0.78},
  ]
  for (let i = 0; i < sideStands.length; i++) {
    const s = sideStands[i]
    const g = k.group(root, `daedalus-rack-${i}`)
    g.position.set(s.pos[0], s.pos[1], s.pos[2])
    g.rotation.y = s.rotY

    k.box(m.wood, [0.74, 0.14, 0.46], [0, 0.07, 0], g)
    k.cyl(m.wood, 0.045, 0.055, 1.56, 8, [-0.28, 0.85, 0], g)
    k.cyl(m.wood, 0.045, 0.055, 1.56, 8, [0.28, 0.85, 0], g)
    k.box(m.brass, [0.68, 0.08, 0.08], [0, 1.62, 0], g)
    // Stacked drafted schematic scrolls
    for (let j = 0; j < 3; j++) {
      k.cyl(m.parchment, 0.055, 0.055, 0.56, 8, [0, 0.42 + j * 0.32, 0], g, [0, 0, Math.PI / 2])
    }

    const rArc = k.arcaneOnly(g)
    k.sphere(m.glowWarm, 0.065, 8, [0, 1.78, 0], rArc)

    const rStm = k.steampunkOnly(g)
    // Pneumatic schematic tube & plumb weight
    k.cyl(m.brass, 0.06, 0.06, 0.52, 8, [0.16, 1.88, 0], rStm)
    k.cone(m.iron, 0.06, 0.14, 6, [-0.14, 1.38, 0.14], rStm, [Math.PI, 0, 0])
  }

  let pulse = 0
  return {
    trigger() {
      pulse = 1.0
    },
    update(dt, time, state) {
      const step = clampStep(dt)
      pulse = Math.max(0, pulse - step * 0.9)
      const ix = state?.interaction
      const work = ix?.workIntensity ?? 0
      const focus = ix?.focusWeight ?? 0

      const flap = Math.sin(time * (1.8 + work * 2.4 + pulse * 3.0)) * (0.16 + work * 0.12 + pulse * 0.18)
      wingL.rotation.z = flap
      wingR.rotation.z = -flap
      jigBase.rotation.y = Math.sin(time * 0.7) * 0.12 + focus * 0.25

      tSquare.position.z = Math.sin(time * 0.9) * 0.14
      blueprintGlyph.rotation.z += step * (0.45 + work * 1.4)
      jigGear.rotation.z -= step * (0.65 + work * 2.0 + pulse * 2.5)

      orreryOuter.rotation.y += step * (0.35 + work * 1.2 + pulse * 1.8)
      orreryInner.rotation.y -= step * (0.62 + work * 1.6 + pulse * 2.2)
      threadCore.position.y = 1.44 + Math.sin(time * 2.0) * 0.04
    },
  }
}

// ---------------------------------------------------------------------------
// 3. LOKI — Norse Illusion Theater · Prism Splice Stage (creative)
//    Primary: Rotating prism mirror lectern & floating crystal splice shards.
//    Secondary: Director frames & stage splice lenses.
// ---------------------------------------------------------------------------
function buildLokiProps(_THREE, k, {accentMat}) {
  const m = k.mats
  const root = k.group(undefined, 'props-loki')

  // Primary sanctuary prop: rotating prism mirror lectern at [1.12, 0, -1.26]
  const lectern = k.group(root, 'loki-prism-lectern')
  lectern.position.set(1.12, 0, -1.26)
  lectern.rotation.y = -0.25

  // Sculpted Norse stage pedestal
  k.cyl(m.stone, 0.36, 0.44, 0.16, 6, [0, 0.08, 0], lectern)
  k.cyl(m.wood, 0.14, 0.22, 0.84, 6, [0, 0.58, 0], lectern)
  k.torus(m.gold, 0.24, 0.024, 12, [0, 0.96, 0], lectern, [Math.PI / 2, 0, 0])

  // Mirror frame lectern top
  const mirrorHead = k.group(lectern, 'loki-mirror-head')
  mirrorHead.position.set(0, 1.18, 0)
  k.box(m.gold, [0.64, 0.46, 0.05], [0, 0, -0.06], mirrorHead, [-0.18, 0, 0])
  k.box(m.glass, [0.54, 0.36, 0.025], [0, 0, -0.03], mirrorHead, [-0.18, 0, 0])

  // Rotating central prism crystal inside gilded gimbal ring
  const prismCore = k.group(lectern, 'loki-prism-core')
  prismCore.position.set(0, 1.66, 0)
  const prismCrystal = k.oct(m.crystal, 0.18, [0, 0, 0], prismCore, [0.75, 1.45, 0.75])
  const gimbal = k.torus(m.gold, 0.32, 0.02, 16, [0, 0, 0], prismCore)

  // Orbiting floating crystal splice shards (orbit radius 0.40 -> max world r <= 2.15)
  const shardRing = k.group(lectern, 'loki-splice-shards')
  shardRing.position.set(0, 1.66, 0)
  const shards = []
  for (let i = 0; i < 4; i++) {
    const a = (i / 4) * TAU
    const s = k.oct(i % 2 === 0 ? m.crystal : accentMat, 0.075, [Math.cos(a) * 0.4, 0, Math.sin(a) * 0.4], shardRing, [0.65, 1.45, 0.4])
    shards.push([s, a])
  }

  // Theme-exclusive lectern props
  const lecArc = k.arcaneOnly(lectern)
  // Floating Norse illusion mirror veil panes
  k.box(m.glass, [0.16, 0.3, 0.015], [-0.36, 1.46, 0.05], lecArc, [0, 0.42, 0.12])
  k.box(m.glass, [0.16, 0.3, 0.015], [0.36, 1.46, 0.05], lecArc, [0, -0.42, -0.12])
  k.torus(m.glowCool, 0.42, 0.014, 16, [0, 1.66, 0], lecArc, [Math.PI / 2, 0, 0])

  const lecStm = k.steampunkOnly(lectern)
  // Mechanical splice reels & brass cinema lenses on lectern flanks
  const reelL = k.cyl(m.brass, 0.13, 0.13, 0.04, 10, [-0.36, 1.18, 0.04], lecStm, [0, 0, Math.PI / 2])
  const reelR = k.cyl(m.brass, 0.13, 0.13, 0.04, 10, [0.36, 1.18, 0.04], lecStm, [0, 0, Math.PI / 2])
  k.cyl(m.iron, 0.065, 0.085, 0.22, 8, [0, 1.38, 0.14], lecStm, [Math.PI / 2, 0, 0])
  k.sphere(m.glowWarm, 0.055, 8, [0, 1.38, 0.25], lecStm)

  // Secondary flank props: Director frames & splice lenses (r >= 6.45, z <= 0.6)
  const frameSpecs = [
    {pos: [-7.05, 0, -0.85], rotY: 0.46},
    {pos: [7.05, 0, -0.85], rotY: -0.46},
    {pos: [5.75, 0, -4.45], rotY: -0.82},
  ]
  const directorLenses = []
  for (let i = 0; i < frameSpecs.length; i++) {
    const fs = frameSpecs[i]
    const g = k.group(root, `loki-director-frame-${i}`)
    g.position.set(fs.pos[0], fs.pos[1], fs.pos[2])
    g.rotation.y = fs.rotY

    // Tripod base
    k.cyl(m.iron, 0.36, 0.42, 0.14, 6, [0, 0.07, 0], g)
    k.cyl(m.wood, 0.06, 0.08, 0.78, 8, [0, 0.52, 0], g)

    // Director viewfinder frame
    k.box(m.gold, [0.84, 0.07, 0.08], [0, 0.94, 0], g)
    k.box(m.gold, [0.84, 0.07, 0.08], [0, 1.88, 0], g)
    k.box(m.brass, [0.07, 0.96, 0.08], [-0.4, 1.41, 0], g)
    k.box(m.brass, [0.07, 0.96, 0.08], [0.4, 1.41, 0], g)

    // Inner splice pane & rotating prism lens
    const lens = k.group(g, `loki-lens-${i}`)
    lens.position.set(0, 1.41, 0)
    k.box(m.glass, [0.64, 0.74, 0.02], [0, 0, 0], lens)
    k.torus(m.gold, 0.2, 0.02, 12, [0, 0, 0.03], lens)
    directorLenses.push(lens)

    const fArc = k.arcaneOnly(g)
    k.oct(m.crystal, 0.11, [0, 1.41, 0.06], fArc, [0.7, 1.35, 0.7])
    k.sphere(m.glowCool, 0.05, 8, [0, 2.02, 0], fArc)

    const fStm = k.steampunkOnly(g)
    // Brass spotlight barrel & geared iris housing
    k.cyl(m.iron, 0.08, 0.11, 0.28, 8, [0, 2.04, 0.06], fStm, [Math.PI / 2, 0, 0])
    k.sphere(m.glowWarm, 0.06, 8, [0, 2.04, 0.2], fStm)
    k.torus(m.iron, 0.26, 0.022, 10, [0, 1.41, -0.04], fStm)
  }

  let pulse = 0
  return {
    trigger() {
      pulse = 1.0
    },
    update(dt, time, state) {
      const step = clampStep(dt)
      pulse = Math.max(0, pulse - step * 0.9)
      const ix = state?.interaction
      const work = ix?.workIntensity ?? 0
      const focus = ix?.focusWeight ?? 0

      prismCrystal.rotation.y += step * (0.9 + work * 2.2 + pulse * 3.4)
      gimbal.rotation.x = Math.sin(time * 0.9) * 0.35 + focus * 0.3
      gimbal.rotation.y += step * (0.55 + work * 1.4)
      mirrorHead.rotation.y = Math.sin(time * 0.65) * 0.18 + focus * 0.25

      shardRing.rotation.y -= step * (0.65 + work * 1.6 + pulse * 2.2)
      for (const [s, a] of shards) {
        s.position.y = Math.sin(time * 2.2 + a * 2) * 0.08
        s.rotation.y = time * 1.4 + a
      }

      reelL.rotation.x += step * (0.8 + work * 2.0)
      reelR.rotation.x -= step * (0.8 + work * 2.0)

      for (let i = 0; i < directorLenses.length; i++) {
        directorLenses[i].rotation.y = Math.sin(time * 0.8 + i * 1.7) * 0.28
      }
    },
  }
}

// ---------------------------------------------------------------------------
// 4. MERLIN — Arthurian Celestial · Starlight Armillary Observatory (browser)
//    Primary: Geared brass armillary sphere & crystal-tipped staff.
//    Secondary: Illuminated star-chart lectern & observatory astrolabe stands.
// ---------------------------------------------------------------------------
function buildMerlinProps(_THREE, k, {accentMat}) {
  const m = k.mats
  const root = k.group(undefined, 'props-merlin')

  // Primary sanctuary prop A: Geared brass armillary sphere at [-1.12, 0, -1.26]
  const armillary = k.group(root, 'merlin-armillary')
  armillary.position.set(-1.12, 0, -1.26)
  armillary.rotation.y = 0.25

  // Stone & brass observatory pedestal
  k.cyl(m.stone, 0.36, 0.44, 0.18, 10, [0, 0.09, 0], armillary)
  k.cyl(m.stone, 0.18, 0.24, 0.68, 10, [0, 0.52, 0], armillary)
  k.cyl(m.brass, 0.28, 0.24, 0.08, 12, [0, 0.9, 0], armillary)
  // Support meridian cradle
  k.arch(m.brass, 0.46, 0.028, 16, [0, 1.4, 0], armillary, [0, 0, Math.PI])

  const sphereCenter = k.group(armillary, 'merlin-armillary-rings')
  sphereCenter.position.set(0, 1.42, 0)
  const ringOuter = k.torus(m.brass, 0.42, 0.024, 18, [0, 0, 0], sphereCenter)
  const ringMid = k.torus(m.gold, 0.34, 0.02, 16, [0, 0, 0], sphereCenter, [Math.PI / 3, 0.4, 0])
  const ringInner = k.torus(m.brass, 0.25, 0.018, 14, [0, 0, 0], sphereCenter, [0.3, Math.PI / 2, 0.4])
  const starCore = k.sphere(m.glowCool, 0.095, 10, [0, 0, 0], sphereCenter)
  k.cyl(m.gold, 0.014, 0.014, 0.84, 6, [0, 0, 0], sphereCenter, [0, 0, 0.35])

  // Primary sanctuary prop B: Crystal-tipped wizard staff in cradle at [1.12, 0, -1.26]
  const staffStand = k.group(root, 'merlin-staff-cradle')
  staffStand.position.set(1.12, 0, -1.26)
  k.cyl(m.stone, 0.14, 0.18, 0.16, 8, [0, 0.08, 0], staffStand)
  k.torus(m.brass, 0.11, 0.018, 10, [0, 0.54, 0], staffStand, [Math.PI / 2, 0, 0])
  const staff = k.group(staffStand, 'merlin-staff')
  staff.position.set(0, 0.16, 0)
  k.cyl(m.wood, 0.028, 0.036, 1.62, 8, [0, 0.81, 0], staff)
  k.torus(m.gold, 0.055, 0.014, 10, [0, 1.56, 0], staff, [Math.PI / 2, 0, 0])
  const staffCrystal = k.oct(m.crystal, 0.11, [0, 1.74, 0], staff, [0.75, 1.45, 0.75])

  // Theme-exclusive armillary trims
  const armArc = k.arcaneOnly(armillary)
  const starHalo = k.group(armArc, 'merlin-star-nodes')
  starHalo.position.set(0, 1.42, 0)
  for (let i = 0; i < 4; i++) {
    const a = (i / 4) * TAU
    k.sphere(m.glowCool, 0.038, 6, [Math.cos(a) * 0.46, Math.sin(a) * 0.2, Math.sin(a) * 0.46], starHalo)
  }
  k.torus(accentMat, 0.16, 0.012, 12, [0, 1.92, 0], armArc, [Math.PI / 2, 0, 0])

  const armStm = k.steampunkOnly(armillary)
  const armGear = k.torus(m.iron, 0.28, 0.024, 12, [0, 0.94, 0], armStm, [Math.PI / 2, 0, 0])
  // Brass sighting ocular mounted alongside the outer meridian
  k.cyl(m.brass, 0.04, 0.055, 0.46, 8, [-0.36, 1.56, 0.08], armStm, [0.85, 0, 0.25])
  k.cyl(m.iron, 0.02, 0.02, 0.44, 6, [-0.28, 0.56, 0.16], armStm)
  k.sphere(m.brass, 0.06, 8, [-0.28, 0.34, 0.16], armStm)

  // Secondary flank prop A: Illuminated star-chart lectern at left flank [-7.05, 0, -0.85]
  const chartLectern = k.group(root, 'merlin-starchart-lectern')
  chartLectern.position.set(-7.05, 0, -0.85)
  chartLectern.rotation.y = 0.52
  k.box(m.stone, [0.76, 0.16, 0.56], [0, 0.08, 0], chartLectern)
  k.cyl(m.wood, 0.14, 0.2, 0.88, 8, [0, 0.58, 0], chartLectern)
  const chartDesk = k.group(chartLectern, 'merlin-chart-top')
  chartDesk.position.set(0, 1.06, 0)
  chartDesk.rotation.x = 0.34
  k.box(m.wood, [0.84, 0.06, 0.58], [0, 0, 0], chartDesk)
  k.box(m.parchment, [0.72, 0.02, 0.46], [0, 0.036, 0], chartDesk)
  k.torus(m.gold, 0.17, 0.014, 14, [0, 0.055, 0], chartDesk, [Math.PI / 2, 0, 0])
  k.sphere(m.glowCool, 0.035, 6, [-0.14, 0.06, -0.06], chartDesk)
  k.sphere(m.glowCool, 0.035, 6, [0.16, 0.06, 0.05], chartDesk)

  const chArc = k.arcaneOnly(chartLectern)
  k.oct(m.crystal, 0.08, [0, 1.62, -0.14], chArc, [0.75, 1.35, 0.75])
  const chStm = k.steampunkOnly(chartLectern)
  k.cyl(m.brass, 0.025, 0.025, 0.52, 6, [0.34, 1.32, -0.18], chStm)
  k.torus(m.brass, 0.12, 0.016, 10, [0.18, 1.48, -0.12], chStm, [Math.PI / 2, 0, 0])

  // Secondary flank props B & C: Observatory spyglass / astrolabe pillars (opposite entranceSide = 1)
  const spySpecs = [
    {pos: [7.05, 0, -0.85], rotY: -0.52},
    {pos: [-5.75, 0, -4.45], rotY: 0.78},
  ]
  const spyHeads = []
  for (let i = 0; i < spySpecs.length; i++) {
    const sp = spySpecs[i]
    const g = k.group(root, `merlin-astrolabe-${i}`)
    g.position.set(sp.pos[0], sp.pos[1], sp.pos[2])
    g.rotation.y = sp.rotY
    k.cyl(m.stone, 0.34, 0.42, 0.18, 8, [0, 0.09, 0], g)
    k.cyl(m.brass, 0.08, 0.12, 1.24, 8, [0, 0.8, 0], g)

    const head = k.group(g, `merlin-spy-head-${i}`)
    head.position.set(0, 1.5, 0)
    k.torus(m.gold, 0.28, 0.022, 14, [0, 0, 0], head)
    k.cyl(m.brass, 0.055, 0.08, 0.62, 8, [0, 0.06, 0], head, [1.1, 0, 0])
    spyHeads.push(head)

    const sArc = k.arcaneOnly(g)
    k.sphere(m.glowCool, 0.07, 8, [0, 1.5, 0], sArc)
    const sStm = k.steampunkOnly(g)
    k.arch(m.iron, 0.34, 0.024, 12, [0, 1.5, 0], sStm, [0, Math.PI / 2, 0])
  }

  let pulse = 0
  return {
    trigger() {
      pulse = 1.0
    },
    update(dt, time, state) {
      const step = clampStep(dt)
      pulse = Math.max(0, pulse - step * 0.9)
      const ix = state?.interaction
      const work = ix?.workIntensity ?? 0
      const focus = ix?.focusWeight ?? 0

      ringOuter.rotation.y += step * (0.42 + work * 1.4 + pulse * 2.2)
      ringMid.rotation.x += step * (0.65 + work * 1.8 + pulse * 2.4)
      ringInner.rotation.z -= step * (0.85 + work * 2.1 + pulse * 2.8)
      starCore.scale.setScalar(1 + Math.sin(time * 2.4) * 0.08 + pulse * 0.25)
      starHalo.rotation.y -= step * (0.5 + work * 1.2)
      armGear.rotation.z += step * (0.6 + work * 1.6)

      staff.rotation.x = focus * 0.18 + Math.sin(time * 1.1) * 0.03
      staffCrystal.rotation.y += step * (1.1 + pulse * 2.8)

      for (let i = 0; i < spyHeads.length; i++) {
        spyHeads[i].rotation.y = Math.sin(time * 0.45 + i * 2.1) * 0.32
      }
    },
  }
}

// ---------------------------------------------------------------------------
// 5. THOTH — Ancient Egyptian · Moonlit Cartography Deck (browser)
//    Primary: Papyrus star-globe & reed stylus stand.
//    Secondary: Lunar pylon citation obelisks.
// ---------------------------------------------------------------------------
function buildThothProps(_THREE, k, {accentMat}) {
  const m = k.mats
  const root = k.group(undefined, 'props-thoth')

  // Primary sanctuary prop A: Papyrus star-globe at [1.12, 0, -1.26]
  const globeBase = k.group(root, 'thoth-star-globe')
  globeBase.position.set(1.12, 0, -1.26)
  globeBase.rotation.y = -0.25

  // Egyptian lotus-capital plinth
  k.box(m.stone, [0.64, 0.16, 0.64], [0, 0.08, 0], globeBase)
  k.cyl(m.stone, 0.16, 0.24, 0.68, 8, [0, 0.5, 0], globeBase)
  k.cyl(m.gold, 0.28, 0.16, 0.14, 10, [0, 0.9, 0], globeBase)

  const globeRig = k.group(globeBase, 'thoth-globe-rig')
  globeRig.position.set(0, 1.38, 0)
  const starGlobe = k.sphere(m.parchment, 0.3, 14, [0, 0, 0], globeRig)
  const bandEq = k.torus(m.gold, 0.34, 0.02, 16, [0, 0, 0], globeRig, [Math.PI / 2, 0, 0])
  const bandMer = k.torus(m.brass, 0.37, 0.018, 16, [0, 0, 0], globeRig, [0.35, 0.4, 0])
  // Lunar crescent crown above globe
  k.arch(m.gold, 0.12, 0.022, 12, [0, 0.48, 0], globeRig, [0, 0, Math.PI * 1.05], Math.PI * 1.1)
  k.sphere(m.glowCool, 0.065, 8, [0, 0.48, 0], globeRig)

  // Primary sanctuary prop B: Reed stylus stand & cartouche scroll at [-1.12, 0, -1.26]
  const stylusStand = k.group(root, 'thoth-stylus-stand')
  stylusStand.position.set(-1.12, 0, -1.26)
  k.box(m.stone, [0.34, 0.12, 0.3], [0, 0.06, 0], stylusStand)
  k.cyl(m.wood, 0.08, 0.11, 0.72, 8, [0, 0.48, 0], stylusStand)
  k.box(m.gold, [0.38, 0.05, 0.28], [0, 0.86, 0], stylusStand)
  // Unfurled cartouche scroll + twin inkwells
  k.box(m.parchment, [0.24, 0.02, 0.18], [-0.04, 0.9, 0.02], stylusStand)
  k.cyl(m.iron, 0.036, 0.042, 0.07, 8, [0.12, 0.92, -0.06], stylusStand)
  k.cyl(m.brass, 0.036, 0.042, 0.07, 8, [0.12, 0.92, 0.06], stylusStand)
  // Articulated reed stylus
  const stylus = k.group(stylusStand, 'thoth-reed-stylus')
  stylus.position.set(0.02, 0.94, 0.02)
  k.cyl(m.gold, 0.01, 0.016, 0.42, 6, [0, 0.2, 0], stylus, [0.25, 0, -0.35])
  k.cone(m.parchment, 0.045, 0.14, 6, [0.09, 0.42, 0.05], stylus, [0.25, 0, -0.35])

  // Theme-exclusive globe trims
  const thArc = k.arcaneOnly(globeBase)
  const lunarHalo = k.torus(accentMat, 0.44, 0.014, 16, [0, 1.38, 0], thArc, [Math.PI / 2, 0, 0])
  k.oct(m.crystal, 0.065, [0.42, 1.38, 0], thArc, [0.7, 1.3, 0.7])
  k.oct(m.crystal, 0.065, [-0.42, 1.38, 0], thArc, [0.7, 1.3, 0.7])

  const thStm = k.steampunkOnly(globeBase)
  const declGear = k.torus(m.iron, 0.24, 0.022, 12, [0, 0.96, 0], thStm, [Math.PI / 2, 0, 0])
  k.cyl(m.brass, 0.08, 0.08, 0.28, 8, [0.36, 0.88, -0.06], thStm, [0, 0, Math.PI / 2])
  k.box(m.iron, [0.05, 0.46, 0.05], [0.36, 1.12, -0.06], thStm)

  // Secondary flank props: Lunar pylon citation obelisks (r >= 6.45, z <= 0.6)
  const pylonSpecs = [
    {pos: [-7.05, 0, -0.85], rotY: 0.46},
    {pos: [7.05, 0, -0.85], rotY: -0.46},
    {pos: [5.75, 0, -4.45], rotY: -0.82},
  ]
  const moonDiscs = []
  for (let i = 0; i < pylonSpecs.length; i++) {
    const ps = pylonSpecs[i]
    const g = k.group(root, `thoth-obelisk-${i}`)
    g.position.set(ps.pos[0], ps.pos[1], ps.pos[2])
    g.rotation.y = ps.rotY

    // Stepped pylon plinth + tapered obelisk shaft + gold pyramidion
    k.box(m.stone, [0.78, 0.2, 0.78], [0, 0.1, 0], g)
    k.cyl(m.stone, 0.22, 0.36, 1.78, 4, [0, 1.09, 0], g, [0, Math.PI / 4, 0])
    k.cone(m.gold, 0.24, 0.36, 4, [0, 2.16, 0], g, [0, Math.PI / 4, 0])
    // Gilded cartouche collar bands
    k.box(m.gold, [0.48, 0.06, 0.48], [0, 0.78, 0], g)
    k.box(m.gold, [0.42, 0.06, 0.42], [0, 1.42, 0], g)

    // Lunar finial disc + crescent
    const finial = k.group(g, `thoth-lunar-finial-${i}`)
    finial.position.set(0, 2.52, 0)
    k.arch(m.gold, 0.16, 0.022, 12, [0, 0, 0], finial, [0, 0, Math.PI], Math.PI)
    k.sphere(m.glowCool, 0.09, 8, [0, 0.06, 0], finial)
    moonDiscs.push(finial)

    const pArc = k.arcaneOnly(g)
    // Glowing citation cartouche plaque on obelisk face
    k.box(accentMat, [0.16, 0.42, 0.04], [0, 1.1, 0.24], pArc)
    k.oct(m.crystal, 0.07, [0, 2.74, 0], pArc, [0.7, 1.25, 0.7])

    const pStm = k.steampunkOnly(g)
    // Brass heliograph dial & iron conduit collar
    k.cyl(m.brass, 0.14, 0.14, 0.04, 10, [0, 1.1, 0.25], pStm, [Math.PI / 2, 0, 0])
    k.torus(m.iron, 0.32, 0.024, 8, [0, 0.48, 0], pStm, [Math.PI / 2, 0, 0])
  }

  let pulse = 0
  return {
    trigger() {
      pulse = 1.0
    },
    update(dt, time, state) {
      const step = clampStep(dt)
      pulse = Math.max(0, pulse - step * 0.9)
      const ix = state?.interaction
      const work = ix?.workIntensity ?? 0
      const focus = ix?.focusWeight ?? 0

      starGlobe.rotation.y += step * (0.35 + work * 1.2 + pulse * 2.0)
      bandEq.rotation.z += step * (0.45 + work * 1.4)
      bandMer.rotation.y -= step * (0.55 + work * 1.6 + pulse * 2.2)
      globeRig.position.y = 1.38 + work * 0.08 + Math.sin(time * 1.5) * 0.03
      lunarHalo.rotation.z += step * 0.45
      declGear.rotation.z -= step * (0.5 + work * 1.5)

      stylus.rotation.z = Math.sin(time * 2.4) * (0.08 + work * 0.12)
      stylusStand.rotation.y = focus * 0.22

      for (let i = 0; i < moonDiscs.length; i++) {
        moonDiscs[i].rotation.y += step * (0.4 + work * 0.9) * (i % 2 ? -1 : 1)
      }
    },
  }
}

// ---------------------------------------------------------------------------
// 6. APOLLO — Ancient Greek · Acoustic Amphitheater (sound)
//    Primary: Giant golden concert harp (arcaneOnly) / brass pipe-organ console (steampunkOnly).
//    Secondary: Hanging bronze resonance bells.
// ---------------------------------------------------------------------------
function buildApolloProps(_THREE, k, {accentMat}) {
  const m = k.mats
  const root = k.group(undefined, 'props-apollo')

  // Primary sanctuary podium at [1.10, 0, -1.26] (shared marble acoustic dais, off-center for yaw=0 visibility)
  const dais = k.group(root, 'apollo-acoustic-dais')
  dais.position.set(1.10, 0, -1.26)
  dais.rotation.y = -0.26
  k.cyl(m.stone, 0.46, 0.52, 0.14, 14, [0, 0.07, 0], dais)
  k.torus(m.gold, 0.47, 0.022, 16, [0, 0.14, 0], dais, [Math.PI / 2, 0, 0])

  // ARCANE ONLY: Giant golden concert harp
  const harpGroup = k.arcaneOnly(dais)
  harpGroup.name = 'apollo-golden-harp'
  // Base pedestal & angled marble/gold soundbox
  k.box(m.gold, [0.58, 0.1, 0.24], [0, 0.19, 0], harpGroup)
  k.cyl(m.gold, 0.048, 0.062, 1.72, 10, [-0.26, 1.08, 0], harpGroup)
  k.sphere(m.gold, 0.075, 10, [-0.26, 1.98, 0], harpGroup)
  // Angled resonance soundboard back
  k.box(m.wood, [0.14, 1.46, 0.18], [0.18, 0.94, 0], harpGroup, [0, 0, 0.24])
  k.box(m.gold, [0.16, 1.44, 0.04], [0.18, 0.94, 0.09], harpGroup, [0, 0, 0.24])
  // Sweeping harmonic crown neck arch
  k.arch(m.gold, 0.34, 0.042, 14, [0.06, 1.66, 0], harpGroup, [0, 0, -0.18], Math.PI * 0.92)
  // Glowing taut concert strings
  const harpStrings = []
  for (let i = 0; i < 6; i++) {
    const sx = -0.18 + i * 0.072
    const h = 1.62 - i * 0.12
    const s = k.cyl(accentMat, 0.009, 0.009, h, 6, [sx, 0.24 + h * 0.5, 0], harpGroup)
    harpStrings.push(s)
  }
  const harmonicHalo = k.torus(m.glowNature, 0.36, 0.014, 16, [0, 1.12, 0], harpGroup, [0, 0, 0])

  // STEAMPUNK ONLY: Brass pipe-organ console
  const organGroup = k.steampunkOnly(dais)
  organGroup.name = 'apollo-pipe-organ'
  // Console cabinet & tiered manual keyboards
  k.box(m.wood, [0.84, 0.78, 0.44], [0, 0.53, -0.02], organGroup)
  k.box(m.iron, [0.88, 0.08, 0.48], [0, 0.94, -0.02], organGroup)
  k.box(m.parchment, [0.68, 0.04, 0.14], [0, 0.84, 0.2], organGroup)
  k.box(m.parchment, [0.68, 0.04, 0.12], [0, 0.91, 0.14], organGroup)
  // Brass stop knobs & pressure gauge
  for (let i = -2; i <= 2; i++) {
    k.sphere(m.brass, 0.024, 6, [i * 0.14, 0.98, 0.21], organGroup)
  }
  const gaugeOrb = k.sphere(m.glowWarm, 0.055, 8, [0, 1.06, 0.22], organGroup)
  // Symmetrical rank of 7 graduated brass & gold organ pipes
  const organPipes = []
  for (let i = -3; i <= 3; i++) {
    const dist = Math.abs(i)
    const pipeH = 1.18 - dist * 0.16
    const pMat = dist % 2 === 0 ? m.gold : m.brass
    const pipe = k.cyl(pMat, 0.036, 0.032, pipeH, 8, [i * 0.11, 0.98 + pipeH * 0.5, -0.08], organGroup)
    k.cone(m.brass, 0.045, 0.08, 8, [i * 0.11, 0.98 + pipeH + 0.04, -0.08], organGroup)
    organPipes.push([pipe, 0.98 + pipeH * 0.5, i])
  }
  k.box(m.iron, [0.82, 0.06, 0.06], [0, 1.48, -0.08], organGroup)

  // Secondary flank props: Hanging bronze resonance bells (r >= 6.45, z <= 0.6)
  const bellSpecs = [
    {pos: [-7.05, 0, -0.85], rotY: 0.48},
    {pos: [7.05, 0, -0.85], rotY: -0.48},
    {pos: [5.75, 0, -4.45], rotY: -0.82},
  ]
  const bells = []
  for (let i = 0; i < bellSpecs.length; i++) {
    const bs = bellSpecs[i]
    const g = k.group(root, `apollo-belfry-${i}`)
    g.position.set(bs.pos[0], bs.pos[1], bs.pos[2])
    g.rotation.y = bs.rotY

    // Twin-column Greek acoustic belfry frame
    k.box(m.stone, [0.88, 0.18, 0.46], [0, 0.09, 0], g)
    k.cyl(m.stone, 0.07, 0.09, 2.02, 8, [-0.34, 1.18, 0], g)
    k.cyl(m.stone, 0.07, 0.09, 2.02, 8, [0.34, 1.18, 0], g)
    k.arch(m.gold, 0.36, 0.045, 14, [0, 2.16, 0], g)
    k.box(m.brass, [0.84, 0.08, 0.12], [0, 2.18, 0], g)

    // Swinging bronze resonance bell pivot
    const bellPivot = k.group(g, `apollo-bell-pivot-${i}`)
    bellPivot.position.set(0, 2.14, 0)
    k.cyl(m.brass, 0.018, 0.018, 0.34, 6, [0, -0.17, 0], bellPivot)
    k.cone(m.gold, 0.24, 0.46, 12, [0, -0.56, 0], bellPivot)
    k.torus(m.brass, 0.24, 0.028, 12, [0, -0.78, 0], bellPivot, [Math.PI / 2, 0, 0])
    k.sphere(m.iron, 0.055, 8, [0, -0.84, 0], bellPivot)
    bells.push(bellPivot)

    const bArc = k.arcaneOnly(g)
    // Glowing harmonic chime rings beneath the bell
    k.torus(m.glowNature, 0.3, 0.015, 14, [0, 1.24, 0], bArc, [Math.PI / 2, 0, 0])
    k.sphere(m.glowNature, 0.06, 8, [0, 2.58, 0], bArc)

    const bStm = k.steampunkOnly(g)
    // Brass striker hammer & acoustic horn
    k.cyl(m.iron, 0.022, 0.022, 0.42, 6, [-0.26, 1.54, 0.14], bStm, [0, 0, -0.45])
    k.cone(m.brass, 0.12, 0.26, 10, [0.34, 1.66, 0.14], bStm, [Math.PI / 2, 0, 0])
  }

  let pulse = 0
  return {
    trigger() {
      pulse = 1.0
    },
    update(dt, time, state) {
      const step = clampStep(dt)
      pulse = Math.max(0, pulse - step * 0.9)
      const ix = state?.interaction
      const work = ix?.workIntensity ?? 0
      const focus = ix?.focusWeight ?? 0

      // Harp string shimmer & harmonic halo
      const amp = 0.12 + work * 0.35 + pulse * 0.45
      for (let i = 0; i < harpStrings.length; i++) {
        const vib = 1 + Math.sin(time * (8 + i * 1.4)) * amp
        harpStrings[i].scale.set(vib, 1, vib)
      }
      harmonicHalo.rotation.y += step * (0.55 + work * 1.4)
      harmonicHalo.scale.setScalar(1 + Math.sin(time * 2.2) * 0.05 + pulse * 0.16)

      // Organ pipe subtle resonance heave
      for (const [pipe, baseY, idx] of organPipes) {
        pipe.position.y = baseY + Math.sin(time * 3.2 + idx * 0.9) * (0.01 + work * 0.025 + pulse * 0.035)
      }
      gaugeOrb.scale.setScalar(1 + Math.sin(time * 2.8) * 0.08 + pulse * 0.25)

      // Swinging resonance bells
      const swingAmp = 0.08 + work * 0.18 + focus * 0.08 + pulse * 0.24
      for (let i = 0; i < bells.length; i++) {
        bells[i].rotation.z = Math.sin(time * 2.1 + i * 1.9) * swingAmp
      }
    },
  }
}

// ---------------------------------------------------------------------------
// Recipes & Public Export
// ---------------------------------------------------------------------------
const RECIPES = Object.freeze({
  golem: Object.freeze({
    id: 'golem',
    zoneId: 'creative',
    inlayStyle: 'mosaic',
    shellStyle: 'studio_terrace',
    entranceId: 'sunbeam_portico',
    entranceSide: -1,
    buildProps: buildGolemProps,
  }),
  daedalus: Object.freeze({
    id: 'daedalus',
    zoneId: 'creative',
    inlayStyle: 'compass',
    shellStyle: 'studio_terrace',
    entranceId: 'sunbeam_portico',
    entranceSide: 1,
    buildProps: buildDaedalusProps,
  }),
  loki: Object.freeze({
    id: 'loki',
    zoneId: 'creative',
    inlayStyle: 'mosaic',
    shellStyle: 'studio_terrace',
    entranceId: 'sunbeam_portico',
    entranceSide: -1,
    buildProps: buildLokiProps,
  }),
  merlin: Object.freeze({
    id: 'merlin',
    zoneId: 'browser',
    inlayStyle: 'compass',
    shellStyle: 'observatory_deck',
    entranceId: 'waystone_arch',
    entranceSide: 1,
    buildProps: buildMerlinProps,
  }),
  thoth: Object.freeze({
    id: 'thoth',
    zoneId: 'browser',
    inlayStyle: 'cartouche',
    shellStyle: 'observatory_deck',
    entranceId: 'waystone_arch',
    entranceSide: -1,
    buildProps: buildThothProps,
  }),
  apollo: Object.freeze({
    id: 'apollo',
    zoneId: 'sound',
    inlayStyle: 'lotus',
    shellStyle: 'amphitheater_falls',
    entranceId: 'acoustic_shell',
    entranceSide: -1,
    buildProps: buildApolloProps,
  }),
})

export const CREATIVE_BROWSER_ROOMS = Object.freeze({
  golem: (THREE, opts) => createGodRealmRoom(THREE, RECIPES.golem, opts),
  daedalus: (THREE, opts) => createGodRealmRoom(THREE, RECIPES.daedalus, opts),
  loki: (THREE, opts) => createGodRealmRoom(THREE, RECIPES.loki, opts),
  merlin: (THREE, opts) => createGodRealmRoom(THREE, RECIPES.merlin, opts),
  thoth: (THREE, opts) => createGodRealmRoom(THREE, RECIPES.thoth, opts),
  apollo: (THREE, opts) => createGodRealmRoom(THREE, RECIPES.apollo, opts),
})
