// Lane 4 — Archives & Telemetry god rooms (notes / telemetry / security).
// 4-layer formula: OS function + cultural workstation + dual-theme props.
// Primary sanctuary: r in [1.15, 2.30], z <= -0.65. Flanks: r >= 6.45, z <= 0.6.
import {createGodRealmRoom} from '../formula.js'

const PARK_NEEDLE_Z = 1.9

function clamp01(v) {
  return Math.min(1, Math.max(0, v))
}

function gpuMetric(gpu, key) {
  const v = gpu?.[key]
  return Number.isFinite(v) ? v : null
}

function parkNeedle(needle) {
  needle.visible = false
  needle.rotation.z = PARK_NEEDLE_Z
}

function primaryRoot(k, name, side = 1) {
  const g = k.group(undefined, name)
  g.position.set(side * 1.16, 0, -1.26)
  g.rotation.y = -side * 0.28
  return g
}

function flankRoot(k, name, side) {
  const g = k.group(undefined, name)
  g.position.set(side * 7.05, 0, -0.85)
  g.rotation.y = side * 0.18
  return g
}

function recipe(id, fields, buildProps) {
  return {id, ...fields, buildProps}
}

function makeRoom(spec) {
  return (THREE, opts) => createGodRealmRoom(THREE, spec, opts)
}

function buildBrigid(_THREE, k, {accentMat}) {
  const desk = primaryRoot(k, 'brigid-lectern', 1)
  k.cyl(k.mats.wood, 0.22, 0.28, 0.72, 8, [0, 0.42, -0.04], desk)
  k.box(k.mats.wood, [0.78, 0.07, 0.42], [0, 0.82, 0.02], desk, [-0.38, 0, 0])
  k.box(k.mats.parchment, [0.52, 0.03, 0.34], [0, 0.9, 0.04], desk, [-0.38, 0.08, 0])
  const folioL = k.box(k.mats.parchment, [0.24, 0.02, 0.3], [-0.13, 0.93, 0.05], desk, [-0.38, 0.12, 0])
  const folioR = k.box(k.mats.parchment, [0.24, 0.02, 0.3], [0.13, 0.93, 0.05], desk, [-0.38, -0.12, 0])
  k.cyl(k.mats.gold, 0.018, 0.022, 0.42, 6, [0.28, 1.02, -0.08], desk, [0.4, 0, 0.55])
  k.box(k.mats.stone, [0.36, 0.22, 0.28], [-0.32, 0.22, -0.18], desk)
  const hearth = k.sphere(k.mats.glowWarm, 0.09, 8, [-0.32, 0.38, -0.16], desk)
  const ag = k.arcaneOnly(desk)
  k.oct(accentMat, 0.08, [0.3, 1.18, -0.02], ag, [0.7, 1.4, 0.7])
  k.sphere(k.mats.glowWarm, 0.07, 8, [0.3, 1.18, -0.02], ag)
  const sg = k.steampunkOnly(desk)
  k.cyl(k.mats.brass, 0.035, 0.045, 0.28, 6, [0.3, 1.08, -0.02], sg)
  k.sphere(k.mats.glowWarm, 0.065, 8, [0.3, 1.24, -0.02], sg)
  k.torus(k.mats.brass, 0.09, 0.018, 10, [0.3, 1.24, -0.02], sg)

  for (const side of [-1, 1]) {
    const shelf = flankRoot(k, `brigid-shelf-${side}`, side)
    k.box(k.mats.wood, [0.92, 1.85, 0.38], [0, 1.02, 0], shelf)
    for (let row = 0; row < 3; row++) {
      k.box(row % 2 ? k.mats.parchment : k.mats.roof, [0.74, 0.18, 0.28], [0, 0.42 + row * 0.48, 0.08], shelf)
    }
    const sag = k.arcaneOnly(shelf)
    k.sphere(k.mats.glowWarm, 0.07, 8, [0, 1.92, 0.06], sag)
    const ssg = k.steampunkOnly(shelf)
    k.cyl(k.mats.brass, 0.04, 0.05, 0.22, 6, [0.28, 1.88, 0.08], ssg)
    k.sphere(k.mats.glowWarm, 0.055, 6, [0.28, 2.02, 0.08], ssg)
  }

  let page = 0
  return {
    trigger() { page = 1 },
    update(dt, t, state) {
      const work = state?.interaction?.workIntensity ?? 0
      page = Math.max(0, page - dt * 0.7)
      const turn = 0.12 + work * 0.35 + page * 0.4 + Math.sin(t * 1.1) * 0.04
      folioL.rotation.y = 0.12 + turn
      folioR.rotation.y = -0.12 - turn
      hearth.scale.setScalar(1 + Math.sin(t * 2.2) * 0.08 + work * 0.18)
    },
  }
}

function buildGanesh(_THREE, k, {accentMat}) {
  const desk = primaryRoot(k, 'ganesh-abacus', -1)
  k.cyl(k.mats.wood, 0.34, 0.4, 0.18, 10, [0, 0.18, -0.02], desk)
  k.torus(accentMat, 0.36, 0.03, 12, [0, 0.28, -0.02], desk, [Math.PI / 2, 0, 0])
  k.box(k.mats.wood, [0.72, 0.08, 0.38], [0, 0.78, 0.02], desk)
  k.box(k.mats.brass, [0.7, 0.52, 0.06], [0, 1.12, -0.12], desk)
  const beads = []
  for (let row = 0; row < 3; row++) {
    k.cyl(k.mats.brass, 0.012, 0.012, 0.62, 6, [0, 0.96 + row * 0.14, -0.08], desk, [0, 0, Math.PI / 2])
    for (let b = 0; b < 4; b++) {
      const bead = k.sphere(row % 2 ? k.mats.gold : k.mats.roof, 0.045, 8, [-0.22 + b * 0.12, 0.96 + row * 0.14, -0.08], desk)
      beads.push({bead, row, b, base: -0.22 + b * 0.12})
    }
  }
  const ag = k.arcaneOnly(desk)
  for (let i = 0; i < 5; i++) {
    const a = (i / 5) * Math.PI * 2
    k.oct(accentMat, 0.07, [Math.sin(a) * 0.28, 0.34, -0.02 + Math.cos(a) * 0.18], ag, [1.1, 0.35, 0.7])
  }
  const sg = k.steampunkOnly(desk)
  k.torus(k.mats.brass, 0.16, 0.025, 10, [0.28, 1.38, -0.1], sg)
  k.cyl(k.mats.iron, 0.04, 0.04, 0.08, 6, [0.28, 1.38, -0.1], sg, [Math.PI / 2, 0, 0])

  for (const side of [-1, 1]) {
    const cab = flankRoot(k, `ganesh-cubby-${side}`, side)
    k.box(k.mats.wood, [0.88, 1.55, 0.4], [0, 0.88, 0], cab)
    for (let r = 0; r < 3; r++) {
      for (let c = -1; c <= 1; c++) {
        k.box(k.mats.parchment, [0.2, 0.28, 0.08], [c * 0.24, 0.42 + r * 0.42, 0.16], cab)
      }
    }
    const cag = k.arcaneOnly(cab)
    k.sphere(accentMat, 0.06, 8, [0, 1.72, 0.08], cag)
    const csg = k.steampunkOnly(cab)
    k.box(k.mats.brass, [0.7, 0.06, 0.08], [0, 1.68, 0.12], csg)
  }

  return {
    trigger() {},
    update(_dt, t, state) {
      const work = state?.interaction?.workIntensity ?? 0
      const slide = Math.sin(t * (1.2 + work * 2.4)) * (0.04 + work * 0.05)
      for (const {bead, row, b, base} of beads) {
        bead.position.x = base + slide * ((row + b) % 2 ? 1 : -1)
      }
    },
  }
}

function buildAtlas(_THREE, k, {accentMat}) {
  const deck = primaryRoot(k, 'atlas-flywheel', 1)
  const flywheel = k.group(deck, 'atlas-flywheel-spin')
  flywheel.position.set(0, 1.12, -0.06)
  k.torus(k.mats.brass, 0.38, 0.045, 16, [0, 0, 0], flywheel)
  k.cyl(k.mats.iron, 0.07, 0.07, 0.1, 8, [0, 0, 0], flywheel, [Math.PI / 2, 0, 0])
  for (let i = 0; i < 6; i++) {
    k.box(k.mats.brass, [0.04, 0.7, 0.04], [0, 0, 0], flywheel, [0, 0, (i / 6) * Math.PI])
  }
  k.cyl(k.mats.stone, 0.16, 0.2, 0.7, 8, [0, 0.4, -0.08], deck)

  const needles = []
  for (let i = 0; i < 3; i++) {
    const gx = -0.32 + i * 0.32
    k.cyl(k.mats.brass, 0.12, 0.12, 0.05, 12, [gx, 1.62, 0.08], deck, [Math.PI / 2, 0, 0])
    k.cyl(k.mats.parchment, 0.09, 0.09, 0.04, 12, [gx, 1.62, 0.1], deck, [Math.PI / 2, 0, 0])
    const needle = k.group(deck, `atlas-needle-${i}`)
    needle.position.set(gx, 1.62, 0.13)
    parkNeedle(needle)
    k.box(k.mats.iron, [0.018, 0.09, 0.014], [0, 0.04, 0], needle)
    needles.push(needle)
  }

  const ag = k.arcaneOnly()
  for (const side of [-1, 1]) {
    const coil = flankRoot(k, `atlas-coil-${side}`, side)
    ag.add(coil)
    k.cyl(k.mats.iron, 0.12, 0.2, 1.7, 8, [0, 0.95, 0], coil)
    k.torus(accentMat, 0.28, 0.035, 12, [0, 1.82, 0], coil, [Math.PI / 2, 0, 0])
    k.sphere(k.mats.glowCool, 0.12, 8, [0, 2.02, 0], coil)
  }

  const sg = k.steampunkOnly()
  const steam = []
  for (const side of [-1, 1]) {
    const boiler = flankRoot(k, `atlas-boiler-${side}`, side)
    sg.add(boiler)
    k.cyl(k.mats.roof, 0.38, 0.4, 1.35, 12, [0, 0.78, 0], boiler)
    k.sphere(k.mats.roof, 0.38, 10, [0, 1.46, 0], boiler, [1, 0.48, 1])
    k.box(k.mats.glowForge, [0.22, 0.18, 0.06], [0, 0.42, 0.28], boiler)
    k.cyl(k.mats.iron, 0.1, 0.12, 0.7, 8, [0, 1.95, -0.08], boiler)
    for (let i = 0; i < 3; i++) {
      const puff = k.sphere(k.mats.parchment, 0.1 + i * 0.02, 8, [side * 0.06, 2.2 + i * 0.16, -0.04], boiler)
      puff.name = `steam-puff-${side < 0 ? i : i + 3}`
      steam.push(puff)
    }
  }

  return {
    trigger() {},
    update(dt, t, state) {
      const gpu = state?.telemetry?.gpu
      const loadRaw = gpuMetric(gpu, 'load_pct')
      const used = gpuMetric(gpu, 'vram_used_gb')
      const total = gpuMetric(gpu, 'vram_total_gb')
      const tempRaw = gpuMetric(gpu, 'temp_c')
      const load = loadRaw === null ? null : clamp01(loadRaw / 100)
      const vram = used === null || total === null || !(total > 0) ? null : clamp01(used / total)
      const temp = tempRaw === null ? null : clamp01((tempRaw - 30) / 60)
      const metrics = [load, vram, temp]
      needles.forEach((needle, i) => {
        const value = metrics[i]
        if (value === null) {
          parkNeedle(needle)
          return
        }
        needle.visible = true
        const target = (0.5 - value) * 3.8
        needle.rotation.z += (target - needle.rotation.z) * Math.min(1, dt * 5)
      })
      const spin = 0.55 + (load ?? 0) * 2.1
      flywheel.rotation.z -= dt * spin
      steam.forEach((puff, i) => {
        const phase = (t * (0.32 + (vram ?? 0) * 0.4) + i * 0.17) % 1
        puff.position.y = 2.15 + phase * 0.85
        puff.scale.setScalar(0.55 + phase * 0.7)
      })
    },
  }
}

function buildHera(_THREE, k, {accentMat}) {
  const vigil = primaryRoot(k, 'hera-vigil', -1)
  k.cyl(k.mats.stone, 0.2, 0.26, 0.7, 8, [0, 0.4, -0.04], vigil)
  const mirror = k.group(vigil, 'hera-mirror')
  mirror.position.set(0, 1.18, 0.02)
  k.torus(k.mats.gold, 0.28, 0.035, 14, [0, 0, 0], mirror)
  k.cyl(k.mats.glass, 0.24, 0.24, 0.04, 14, [0, 0, 0], mirror, [Math.PI / 2, 0, 0])
  const diadem = k.torus(accentMat, 0.34, 0.028, 16, [0, 1.58, -0.04], vigil, [Math.PI / 2, 0, 0])
  k.oct(k.mats.gold, 0.07, [0, 1.72, -0.04], vigil, [0.8, 1.3, 0.8])
  const ag = k.arcaneOnly(vigil)
  k.sphere(k.mats.crystal, 0.08, 8, [0, 1.18, 0.08], ag)
  k.oct(accentMat, 0.06, [0.22, 1.58, -0.04], ag)
  const sg = k.steampunkOnly(vigil)
  k.torus(k.mats.brass, 0.3, 0.03, 12, [0, 1.18, 0.02], sg)
  k.cyl(k.mats.brass, 0.03, 0.04, 0.16, 6, [0, 1.78, -0.04], sg)

  for (const side of [-1, 1]) {
    const ped = flankRoot(k, `hera-pedestal-${side}`, side)
    k.cyl(k.mats.stone, 0.22, 0.28, 1.15, 8, [0, 0.62, 0], ped)
    k.box(k.mats.gold, [0.42, 0.08, 0.42], [0, 1.22, 0], ped)
    const pag = k.arcaneOnly(ped)
    k.sphere(k.mats.glowCool, 0.1, 8, [0, 1.4, 0], pag)
    k.oct(k.mats.crystal, 0.09, [0, 1.58, 0], pag, [0.7, 1.5, 0.7])
    const psg = k.steampunkOnly(ped)
    k.cyl(k.mats.brass, 0.08, 0.1, 0.28, 8, [0, 1.4, 0], psg)
    k.sphere(k.mats.glowCool, 0.08, 8, [0, 1.58, 0], psg)
  }

  return {
    trigger() {},
    update(dt, t, state) {
      const focus = state?.interaction?.focusWeight ?? 0
      const work = state?.interaction?.workIntensity ?? 0
      mirror.rotation.y = Math.sin(t * 0.45) * 0.18 + focus * 0.55
      diadem.rotation.z += dt * (0.25 + work * 1.1)
    },
  }
}

function buildCerberus(_THREE, k, {accentMat}) {
  const vault = primaryRoot(k, 'cerberus-vault', 1)
  k.box(k.mats.stone, [0.84, 0.14, 0.36], [0, 0.07, -0.06], vault)
  k.box(k.mats.iron, [0.14, 0.68, 0.22], [-0.30, 0.44, -0.06], vault)
  k.box(k.mats.iron, [0.14, 0.68, 0.22], [0.30, 0.44, -0.06], vault)
  k.box(k.mats.iron, [0.22, 0.40, 0.14], [0, 0.30, -0.02], vault)
  k.cyl(k.mats.iron, 0.42, 0.42, 0.12, 16, [0, 1.05, -0.08], vault, [Math.PI / 2, 0, 0])
  k.torus(k.mats.brass, 0.44, 0.04, 16, [0, 1.05, -0.02], vault)
  const wheel = k.group(vault, 'cerberus-wheel')
  wheel.position.set(0, 1.05, 0.06)
  k.torus(k.mats.gold, 0.22, 0.03, 12, [0, 0, 0], wheel)
  for (let i = 0; i < 3; i++) {
    k.box(k.mats.gold, [0.04, 0.42, 0.04], [0, 0, 0], wheel, [0, 0, (i / 3) * Math.PI])
  }
  k.box(k.mats.iron, [0.28, 0.1, 0.08], [0, 0.52, 0.02], vault)
  k.box(accentMat, [0.16, 0.05, 0.04], [0, 0.52, 0.07], vault)
  const ag = k.arcaneOnly(vault)
  k.torus(k.mats.glowWard, 0.48, 0.03, 6, [0, 1.05, -0.14], ag)
  const sg = k.steampunkOnly(vault)
  k.torus(k.mats.iron, 0.5, 0.035, 12, [0, 1.05, -0.14], sg)
  k.cyl(k.mats.brass, 0.05, 0.05, 0.1, 6, [0.34, 1.05, 0.02], sg, [Math.PI / 2, 0, 0])

  const wards = []
  for (const side of [-1, 1]) {
    for (let i = 0; i < 2; i++) {
      const pylon = flankRoot(k, `cerberus-pylon-${side}-${i}`, side)
      pylon.position.x = side * (6.95 + i * 0.35)
      pylon.position.z = -0.75 - i * 2.55
      k.cyl(k.mats.stone, 0.14, 0.18, 1.55, 6, [0, 0.82, 0], pylon)
      const hex = k.torus(accentMat, 0.2, 0.03, 6, [0, 1.62, 0], pylon)
      wards.push(hex)
      const pag = k.arcaneOnly(pylon)
      k.cone(k.mats.ice, 0.12, 0.42, 5, [0, 1.92, 0], pag)
      const psg = k.steampunkOnly(pylon)
      k.box(k.mats.iron, [0.22, 0.18, 0.22], [0, 1.78, 0], psg)
    }
  }

  return {
    trigger() {},
    update(dt, t, state) {
      const work = state?.interaction?.workIntensity ?? 0
      wheel.rotation.z += dt * (0.2 + work * 1.4)
      wards.forEach((hex, i) => {
        hex.rotation.z = t * (0.2 + work * 0.8) + i * 0.4
      })
    },
  }
}

function buildAnubis(_THREE, k, {accentMat}) {
  const hall = primaryRoot(k, 'anubis-scale', -1)
  k.cyl(k.mats.gold, 0.05, 0.07, 1.15, 8, [0, 0.62, -0.04], hall)
  const beam = k.group(hall, 'anubis-beam')
  beam.position.set(0, 1.22, -0.04)
  k.box(k.mats.gold, [0.72, 0.04, 0.04], [0, 0, 0], beam)
  k.cyl(k.mats.gold, 0.11, 0.11, 0.03, 10, [-0.3, -0.22, 0], beam)
  k.cyl(k.mats.gold, 0.11, 0.11, 0.03, 10, [0.3, -0.22, 0], beam)
  k.cyl(k.mats.brass, 0.01, 0.01, 0.2, 6, [-0.3, -0.1, 0], beam)
  k.cyl(k.mats.brass, 0.01, 0.01, 0.2, 6, [0.3, -0.1, 0], beam)
  const feather = k.cone(k.mats.parchment, 0.05, 0.22, 6, [0.3, -0.08, 0], beam)
  k.oct(accentMat, 0.06, [-0.3, -0.16, 0], beam)
  const ag = k.arcaneOnly(hall)
  k.sphere(k.mats.glowWard, 0.06, 8, [0, 1.38, -0.04], ag)
  const sg = k.steampunkOnly(hall)
  k.torus(k.mats.brass, 0.08, 0.018, 10, [0, 1.22, 0.04], sg)
  k.cyl(k.mats.iron, 0.03, 0.03, 0.12, 6, [0, 1.22, 0.04], sg, [Math.PI / 2, 0, 0])

  const flames = []
  for (const side of [-1, 1]) {
    const obelisk = flankRoot(k, `anubis-obelisk-${side}`, side)
    k.box(k.mats.stone, [0.28, 1.85, 0.28], [0, 0.98, 0], obelisk)
    k.cone(k.mats.gold, 0.16, 0.28, 4, [0, 2.02, 0], obelisk)
    k.cyl(k.mats.stone, 0.16, 0.2, 0.22, 8, [0, 0.18, 0.22], obelisk)
    const flame = k.sphere(k.mats.glowWarm, 0.09, 8, [0, 0.38, 0.22], obelisk)
    flames.push(flame)
    const oag = k.arcaneOnly(obelisk)
    k.oct(k.mats.gold, 0.08, [0, 1.55, 0.16], oag, [0.6, 1.4, 0.4])
    const osg = k.steampunkOnly(obelisk)
    k.cyl(k.mats.brass, 0.05, 0.06, 0.2, 6, [0, 0.42, 0.22], osg)
  }

  return {
    trigger() {},
    update(_dt, t, state) {
      const work = state?.interaction?.workIntensity ?? 0
      beam.rotation.z = Math.sin(t * (0.6 + work * 1.4)) * (0.04 + work * 0.08)
      feather.rotation.z = Math.sin(t * 1.3) * 0.12
      flames.forEach((flame, i) => {
        flame.scale.setScalar(1 + Math.sin(t * 3.1 + i) * 0.1 + work * 0.15)
      })
    },
  }
}

const BRIGID = recipe('brigid', {
  zoneId: 'notes',
  inlayStyle: 'mosaic',
  shellStyle: 'curved_library',
  entranceId: 'owl_lintel',
  entranceSide: -1,
}, buildBrigid)

const GANESH = recipe('ganesh', {
  zoneId: 'notes',
  inlayStyle: 'lotus',
  shellStyle: 'curved_library',
  entranceId: 'owl_lintel',
  entranceSide: 1,
}, buildGanesh)

const ATLAS = recipe('atlas', {
  zoneId: 'telemetry',
  inlayStyle: 'circuit',
  shellStyle: 'industrial_boiler',
  entranceId: 'storm_breaker_airlock',
  entranceSide: 1,
}, buildAtlas)

const HERA = recipe('hera', {
  zoneId: 'telemetry',
  inlayStyle: 'circuit',
  shellStyle: 'industrial_boiler',
  entranceId: 'storm_breaker_airlock',
  entranceSide: -1,
}, buildHera)

const CERBERUS = recipe('cerberus', {
  zoneId: 'security',
  inlayStyle: 'ward_hex',
  shellStyle: 'fortress_bastion',
  entranceId: 'bifrost_drawbridge',
  entranceSide: -1,
}, buildCerberus)

const ANUBIS = recipe('anubis', {
  zoneId: 'security',
  inlayStyle: 'cartouche',
  shellStyle: 'fortress_bastion',
  entranceId: 'catacomb_seal',
  entranceSide: 1,
}, buildAnubis)

export const ARCHIVES_TELEMETRY_ROOMS = Object.freeze({
  brigid: makeRoom(BRIGID),
  ganesh: makeRoom(GANESH),
  atlas: makeRoom(ATLAS),
  hera: makeRoom(HERA),
  cerberus: makeRoom(CERBERUS),
  anubis: makeRoom(ANUBIS),
})
