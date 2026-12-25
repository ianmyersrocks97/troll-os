// Lane 5 World Tree rooms: Arcade (Pele, Athena), Comms (Hermes, Iris),
// Backup (Odin), Kernel (Gaia). Each factory follows the 4-layer formula.
import {createGodRealmRoom} from '../formula.js'

const TAU = Math.PI * 2

function pulseApi(onTrigger, onUpdate) {
  let pulse = 0
  return {
    trigger() { pulse = 1; onTrigger?.() },
    update(dt, time, state = {}) {
      pulse = Math.max(0, pulse - dt * 0.85)
      onUpdate(dt, time, state, pulse)
    },
  }
}

function flankPair(k, mat, size, y, z, parent) {
  k.box(mat, size, [-7.15, y, z], parent)
  k.box(mat, size, [7.15, y, z], parent)
}

function buildPele(_THREE, k, {accentMat}) {
  const sanctuary = k.group(undefined, 'pele-sand-table')
  sanctuary.position.set(1.10, 0, 0.42)
  for (const lx of [-0.32, 0.32]) {
    for (const lz of [-1.52, -1.84]) {
      k.cyl(k.mats.stone, 0.055, 0.065, 0.22, 6, [lx, 0.11, lz], sanctuary)
    }
  }
  k.box(k.mats.stone, [0.82, 0.12, 0.46], [0, 0.28, -1.68], sanctuary)
  k.box(k.mats.lava, [0.64, 0.03, 0.32], [0, 0.355, -1.68], sanctuary)
  k.box(accentMat, [0.18, 0.04, 0.18], [-0.22, 0.38, -1.78], sanctuary)
  k.box(k.mats.gold, [0.18, 0.04, 0.18], [0.22, 0.38, -1.58], sanctuary)

  const ag = k.arcaneOnly(sanctuary)
  const dice = []
  for (let i = 0; i < 3; i++) {
    dice.push(k.oct(k.mats.iron, 0.09, [-0.18 + i * 0.18, 0.48, -1.68], ag, [1, 1, 1], [0.4, i * 0.7, 0.2]))
  }

  const sg = k.steampunkOnly(sanctuary)
  k.cyl(k.mats.brass, 0.035, 0.04, 0.42, 6, [-0.38, 0.52, -1.78], sg)
  const lever = k.box(k.mats.brass, [0.06, 0.28, 0.06], [-0.38, 0.78, -1.78], sg, [0.35, 0, 0])
  const wheel = k.group(sg, 'pele-marquee-wheel')
  wheel.position.set(0.38, 0.78, -1.82)
  k.torus(k.mats.gold, 0.22, 0.028, 12, [0, 0, 0], wheel)
  for (let i = 0; i < 4; i++) k.box(k.mats.brass, [0.03, 0.42, 0.03], [0, 0, 0], wheel, [0, 0, (i / 4) * TAU])
  k.sphere(k.mats.glowWarm, 0.045, 6, [0, 0, 0.04], wheel)

  for (const [x, z] of [[-7.05, -0.85], [7.05, -0.85], [-7.05, -3.15], [7.05, -3.15]]) {
    k.cyl(k.mats.wood, 0.05, 0.07, 1.15, 6, [x, 0.58, z])
    k.cone(k.mats.glowForge, 0.11, 0.22, 6, [x, 1.26, z])
  }

  return pulseApi(null, (dt, t, _st, pulse) => {
    const spin = 0.6 + pulse * 4.2
    dice.forEach((d, i) => {
      d.rotation.x += dt * spin * (1.1 + i * 0.15)
      d.rotation.y += dt * spin * (0.8 + i * 0.2)
      d.position.y = 0.48 + Math.abs(Math.sin(t * 2.4 + i)) * 0.05 + pulse * 0.06
    })
    wheel.rotation.z += dt * (0.45 + pulse * 2.4)
    lever.rotation.x = 0.35 + Math.sin(t * 1.6) * 0.08 + pulse * 0.25
  })
}

function buildAthena(_THREE, k, {accentMat}) {
  const sanctuary = k.group(undefined, 'athena-loom')
  sanctuary.position.set(-1.10, 0, 0.44)
  for (const lx of [-0.32, 0.32]) {
    for (const lz of [-1.43, -1.73]) {
      k.cyl(k.mats.stone, 0.045, 0.055, 0.26, 6, [lx, 0.13, lz], sanctuary)
    }
  }
  k.box(k.mats.stone, [0.76, 0.08, 0.16], [0, 0.04, -1.92], sanctuary)
  k.box(k.mats.stone, [0.78, 0.1, 0.42], [0, 0.3, -1.58], sanctuary)
  k.box(k.mats.parchment, [0.52, 0.02, 0.28], [0, 0.36, -1.58], sanctuary)
  k.cyl(k.mats.gold, 0.035, 0.04, 1.24, 6, [-0.32, 0.62, -1.92], sanctuary)
  k.cyl(k.mats.gold, 0.035, 0.04, 1.24, 6, [0.32, 0.62, -1.92], sanctuary)
  k.box(k.mats.gold, [0.72, 0.06, 0.08], [0, 1.24, -1.92], sanctuary)
  k.box(accentMat, [0.62, 0.04, 0.04], [0, 0.92, -1.9], sanctuary)

  const ag = k.arcaneOnly(sanctuary)
  const threads = []
  for (let i = 0; i < 5; i++) {
    threads.push(k.cyl(k.mats.glowWarm, 0.012, 0.012, 0.72, 5, [-0.24 + i * 0.12, 0.86, -1.9], ag))
  }
  k.oct(k.mats.crystal, 0.08, [0, 1.38, -1.92], ag, [0.7, 1.2, 0.7])

  const sg = k.steampunkOnly(sanctuary)
  const shuttle = k.box(k.mats.brass, [0.16, 0.05, 0.08], [0, 0.7, -1.88], sg)
  k.torus(k.mats.iron, 0.12, 0.025, 10, [0.38, 0.62, -1.78], sg, [Math.PI / 2, 0, 0])
  k.cyl(k.mats.brass, 0.03, 0.03, 0.18, 6, [-0.38, 0.48, -1.78], sg)

  for (const side of [-1, 1]) {
    const x = side * 7.05
    k.box(k.mats.stone, [0.42, 0.72, 0.32], [x, 0.48, -0.85])
    k.box(k.mats.parchment, [0.08, 0.85, 0.28], [x, 1.22, -0.85])
    k.sphere(k.mats.gold, 0.08, 6, [x, 1.72, -0.78])
    k.oct(k.mats.glowWarm, 0.07, [x, 1.52, -0.72])
  }

  return pulseApi(null, (dt, t, _st, pulse) => {
    threads.forEach((th, i) => {
      th.scale.y = 1 + Math.sin(t * 2.2 + i) * 0.06 + pulse * 0.12
    })
    shuttle.position.x = Math.sin(t * (1.4 + pulse * 3)) * 0.22
  })
}

function buildHermes(_THREE, k, {accentMat}) {
  const sanctuary = k.group(undefined, 'hermes-lighthouse')
  sanctuary.position.set(1.10, 0, 0.46)
  k.cyl(k.mats.stone, 0.22, 0.28, 0.95, 8, [0, 0.58, -1.74], sanctuary)
  k.cyl(k.mats.glass, 0.2, 0.2, 0.28, 8, [0, 1.18, -1.74], sanctuary)
  k.cone(k.mats.roof, 0.26, 0.22, 8, [0, 1.42, -1.74], sanctuary)
  const fresnel = k.group(sanctuary, 'hermes-fresnel')
  fresnel.position.set(0, 1.18, -1.74)
  k.torus(accentMat, 0.18, 0.025, 12, [0, 0, 0], fresnel, [Math.PI / 2, 0, 0])
  k.torus(k.mats.glass, 0.14, 0.02, 10, [0, 0.06, 0], fresnel, [Math.PI / 2, 0, 0])
  k.sphere(k.mats.glowWarm, 0.07, 6, [0, 0, 0], fresnel)
  k.cyl(k.mats.brass, 0.012, 0.012, 0.55, 5, [0.28, 0.95, -1.62], sanctuary)
  const bell = k.cone(k.mats.gold, 0.08, 0.12, 8, [0.28, 0.64, -1.62], sanctuary)

  const ag = k.arcaneOnly(sanctuary)
  k.oct(k.mats.crystal, 0.07, [0, 1.58, -1.74], ag, [0.6, 1.3, 0.6])

  const sg = k.steampunkOnly(sanctuary)
  k.cyl(k.mats.brass, 0.04, 0.05, 0.22, 6, [-0.26, 0.42, -1.62], sg)
  k.sphere(k.mats.glowForge, 0.05, 6, [-0.26, 0.58, -1.62], sg)

  k.cyl(k.mats.wood, 0.06, 0.08, 1.85, 6, [-7.05, 0.95, -0.85])
  k.box(k.mats.brass, [0.42, 0.05, 0.05], [-7.05, 1.72, -0.85])
  k.cyl(k.mats.iron, 0.015, 0.015, 0.55, 5, [-6.92, 1.42, -0.85])
  k.sphere(k.mats.glowWarm, 0.06, 6, [-7.05, 1.92, -0.85])

  k.cyl(k.mats.gold, 0.045, 0.055, 1.55, 6, [7.05, 0.8, -0.85])
  k.torus(k.mats.gold, 0.16, 0.025, 10, [7.05, 1.62, -0.85], undefined, [0, Math.PI / 2, 0])
  k.arch(k.mats.parchment, 0.18, 0.03, 8, [6.92, 1.48, -0.85], undefined, [0, 0.4, 0.2], Math.PI)
  k.arch(k.mats.parchment, 0.18, 0.03, 8, [7.18, 1.48, -0.85], undefined, [0, -0.4, -0.2], Math.PI)

  return pulseApi(null, (dt, t, _st, pulse) => {
    fresnel.rotation.y += dt * (0.7 + pulse * 2.2)
    bell.rotation.z = Math.sin(t * (4 + pulse * 8)) * (0.08 + pulse * 0.35)
  })
}

function buildIris(_THREE, k, {accentMat}) {
  const sanctuary = k.group(undefined, 'iris-davit')
  sanctuary.position.set(-1.10, 0, 0.44)
  k.cyl(k.mats.wood, 0.045, 0.055, 1.05, 6, [-0.28, 0.64, -1.78], sanctuary)
  k.box(k.mats.wood, [0.52, 0.05, 0.05], [0.02, 1.14, -1.78], sanctuary)
  k.box(k.mats.roof, [0.16, 0.22, 0.02], [0.18, 0.96, -1.74], sanctuary, [0, 0, 0.15])
  k.box(accentMat, [0.16, 0.22, 0.02], [0.18, 0.72, -1.74], sanctuary, [0, 0, -0.12])
  const reel = k.group(sanctuary, 'iris-lantern-reel')
  reel.position.set(0.22, 0.78, -1.62)
  k.torus(k.mats.brass, 0.16, 0.025, 10, [0, 0, 0], reel)
  const lanterns = []
  for (let i = 0; i < 3; i++) {
    const a = (i / 3) * TAU
    lanterns.push(k.sphere(k.mats.glowWarm, 0.055, 6, [Math.cos(a) * 0.16, Math.sin(a) * 0.16, 0.04], reel))
  }

  const ag = k.arcaneOnly()
  for (const side of [-1, 1]) {
    const x = side * 7.05
    k.arch(k.mats.stone, 0.38, 0.06, 10, [x, 0.85, -0.85], ag)
    k.box(k.mats.stone, [0.12, 0.7, 0.12], [x - 0.38, 0.4, -0.85], ag)
    k.box(k.mats.stone, [0.12, 0.7, 0.12], [x + 0.38, 0.4, -0.85], ag)
    k.oct(k.mats.parchment, 0.08, [x, 0.72, -0.75], ag, [1.4, 0.5, 0.8])
  }

  const sg = k.steampunkOnly()
  for (const [x, z] of [[-7.05, -0.85], [7.05, -0.85], [-7.05, -2.85], [7.05, -2.85]]) {
    k.cyl(k.mats.iron, 0.1, 0.13, 0.42, 8, [x, 0.28, z], sg)
    k.torus(k.mats.brass, 0.12, 0.025, 8, [x, 0.5, z], sg, [Math.PI / 2, 0, 0])
  }

  return pulseApi(null, (dt, t, _st, pulse) => {
    reel.rotation.z += dt * (0.55 + pulse * 2.6)
    lanterns.forEach((ln, i) => {
      ln.scale.setScalar(1 + Math.sin(t * 2.4 + i) * 0.08 + pulse * 0.18)
    })
  })
}

function buildOdin(_THREE, k, {accentMat}) {
  const sanctuary = k.group(undefined, 'odin-hourglass')
  sanctuary.position.set(1.10, 0, 0.44)
  k.box(k.mats.stone, [0.72, 0.12, 0.28], [0, 0.06, -1.72], sanctuary)
  k.cyl(k.mats.brass, 0.04, 0.05, 1.30, 6, [-0.28, 0.77, -1.72], sanctuary)
  k.cyl(k.mats.brass, 0.04, 0.05, 1.30, 6, [0.28, 0.77, -1.72], sanctuary)
  k.box(k.mats.brass, [0.62, 0.05, 0.12], [0, 0.52, -1.72], sanctuary)
  k.box(k.mats.brass, [0.62, 0.05, 0.12], [0, 1.42, -1.72], sanctuary)
  const glass = k.group(sanctuary, 'odin-hourglass-glass')
  glass.position.set(0, 0.97, -1.72)
  k.cone(k.mats.glowWard, 0.2, 0.38, 8, [0, -0.2, 0], glass)
  k.cone(k.mats.glowWard, 0.2, 0.38, 8, [0, 0.2, 0], glass, [Math.PI, 0, 0])
  k.cyl(k.mats.glass, 0.045, 0.045, 0.08, 6, [0, 0, 0], glass)
  k.torus(accentMat, 0.22, 0.02, 10, [0, 0, 0], glass, [Math.PI / 2, 0, 0])

  const ag = k.arcaneOnly()
  const agRack = k.group(ag, 'odin-archive-rack-arcane')
  agRack.position.set(6.95, 0, -3.15)
  agRack.rotation.y = -0.58
  k.cyl(k.mats.stone, 0.28, 0.32, 0.22, 8, [0, 0.11, 0], agRack)
  for (let i = -2; i <= 2; i++) {
    k.cyl(k.mats.iron, 0.07, 0.07, 0.55, 6, [i * 0.18, 0.49, 0], agRack)
    k.sphere(k.mats.glowWard, 0.04, 6, [i * 0.18, 0.81, 0], agRack)
  }

  const sg = k.steampunkOnly()
  const sgRack = k.group(sg, 'odin-archive-rack-steampunk')
  sgRack.position.set(6.95, 0, -3.15)
  sgRack.rotation.y = -0.58
  k.box(k.mats.iron, [0.95, 0.55, 0.28], [0, 0.275, 0], sgRack)
  for (let i = -2; i <= 2; i++) k.cyl(k.mats.brass, 0.06, 0.06, 0.48, 6, [i * 0.16, 0.78, 0.03], sgRack)

  for (const side of [-1, 1]) {
    const x = side * 7.05
    k.cyl(k.mats.stone, 0.12, 0.16, 1.35, 6, [x, 0.7, -0.85])
    k.box(k.mats.wood, [0.28, 0.06, 0.22], [x, 1.4, -0.85])
    k.oct(k.mats.iron, 0.1, [x, 1.54, -0.82], undefined, [1.3, 0.7, 0.9])
    k.cone(k.mats.iron, 0.05, 0.12, 5, [x + side * 0.08, 1.54, -0.72], undefined, [0.4, 0, side * 0.6])
  }

  let flip = 0
  return {
    trigger() { flip = Math.PI },
    update(dt, _t, _st) {
      if (flip > 0.01) {
        const step = Math.min(flip, dt * 4.2)
        glass.rotation.x += step
        flip -= step
      }
    },
  }
}

function buildGaia(_THREE, k, {accentMat}) {
  const sanctuary = k.group(undefined, 'gaia-root-core')
  sanctuary.position.set(-1.10, 0, 0.46)
  k.cyl(k.mats.stone, 0.32, 0.38, 0.16, 8, [0, 0.2, -1.72], sanctuary)
  k.torus(accentMat, 0.28, 0.025, 12, [0, 0.3, -1.72], sanctuary, [Math.PI / 2, 0, 0])

  const ag = k.arcaneOnly(sanctuary)
  const core = k.oct(k.mats.crystal, 0.22, [0, 1.05, -1.72], ag, [0.85, 1.35, 0.85])
  k.torus(k.mats.glowCrown, 0.28, 0.02, 12, [0, 1.05, -1.72], ag, [Math.PI / 2, 0, 0])

  const sg = k.steampunkOnly(sanctuary)
  const wheel = k.group(sg, 'gaia-manifold-wheel')
  wheel.position.set(0, 1.02, -1.72)
  k.torus(k.mats.brass, 0.26, 0.035, 12, [0, 0, 0], wheel)
  k.cyl(k.mats.iron, 0.05, 0.05, 0.12, 6, [0, 0, 0], wheel, [Math.PI / 2, 0, 0])
  for (let i = 0; i < 4; i++) k.box(k.mats.brass, [0.04, 0.48, 0.04], [0, 0, 0], wheel, [0, 0, (i / 4) * TAU])
  k.sphere(k.mats.glowForge, 0.06, 6, [0, 0, 0.06], wheel)

  for (const side of [-1, 1]) {
    const x = side * 7.05
    k.cyl(k.mats.wood, 0.1, 0.14, 1.45, 6, [x, 0.74, -0.85])
    k.torus(k.mats.wood, 0.16, 0.035, 8, [x, 0.55, -0.85], undefined, [Math.PI / 2, 0, 0])
    k.torus(k.mats.wood, 0.15, 0.03, 8, [x, 0.95, -0.85], undefined, [Math.PI / 2, 0.4, 0])
    k.cyl(k.mats.brass, 0.04, 0.04, 0.85, 6, [x + side * 0.18, 0.7, -0.65])
    k.sphere(k.mats.glowCrown, 0.06, 6, [x, 1.52, -0.85])
  }
  flankPair(k, k.mats.stone, [0.55, 0.12, 0.28], 0.14, -3.25)

  return pulseApi(null, (dt, t, _st, pulse) => {
    const s = 1 + Math.sin(t * 2.2) * 0.06 + pulse * 0.18
    core.position.y = 1.05 + Math.sin(t * 1.4) * 0.05 + pulse * 0.06
    core.rotation.y += dt * (0.7 + pulse * 2.2)
    core.scale.set(0.85 * s, 1.35 * s, 0.85 * s)
    wheel.rotation.z += dt * (0.55 + pulse * 2.4)
  })
}

function room(id, fields, buildProps) {
  const recipe = {id, ...fields, buildProps}
  return (THREE, opts) => createGodRealmRoom(THREE, recipe, opts)
}

export const ARCADE_COMMS_ROOTS_ROOMS = Object.freeze({
  pele: room('pele', {
    zoneId: 'arcade', inlayStyle: 'senet', shellStyle: 'colosseum_carnival',
    entranceId: 'triumphal_marquee', entranceSide: -1,
    roomName: 'Caldera Arena Plaza', entranceName: 'The Triumphal Marquee',
    culture: 'Polynesian / Volcanic',
  }, buildPele),
  athena: room('athena', {
    zoneId: 'arcade', inlayStyle: 'senet', shellStyle: 'colosseum_carnival',
    entranceId: 'triumphal_marquee', entranceSide: 1,
    roomName: 'Athenian Strategy Colosseum', entranceName: 'The Triumphal Marquee',
    culture: 'Ancient Greek Strategic',
  }, buildAthena),
  hermes: room('hermes', {
    zoneId: 'comms', inlayStyle: 'compass', shellStyle: 'harbor_pier',
    entranceId: 'harbor_pier_gate', entranceSide: 1,
    roomName: 'Beacon Pier & Telegraph', entranceName: 'The Harbor Pier Gate',
    culture: 'Mediterranean Maritime',
  }, buildHermes),
  iris: room('iris', {
    zoneId: 'comms', inlayStyle: 'waves', shellStyle: 'harbor_pier',
    entranceId: 'harbor_pier_gate', entranceSide: -1,
    roomName: 'Lantern & Dove Quay', entranceName: 'The Harbor Pier Gate',
    culture: 'Greek Harbor Sky-Bridge',
  }, buildIris),
  odin: room('odin', {
    zoneId: 'backup', inlayStyle: 'vault_ring', shellStyle: 'catacomb_vault',
    entranceId: 'catacomb_seal', entranceSide: -1,
    roomName: 'Runestone Archive Vault', entranceName: 'The Catacomb Seal',
    culture: 'Norse Vault Catacomb',
  }, buildOdin),
  gaia: room('gaia', {
    zoneId: 'kernel', inlayStyle: 'circuit', shellStyle: 'root_cavern',
    entranceId: 'root_heart_iris', entranceSide: 1,
    roomName: 'Root-Heart Sanctuary', entranceName: 'The Root-Heart Iris',
    culture: 'Primordial Earth Shrine',
  }, buildGaia),
})
