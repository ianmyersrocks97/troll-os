// Shared procedural 3D kits for the 4-layer World Tree room formula:
// - Reusable geometry/material tracker with strict Arcane/Steampunk theme-group toggling & idempotent dispose
// - 180-degree perimeter architectural shells (BackSide inner arcs so rear camera orbit stays unobstructed)
// - All 13 named Cultural Entrance Thresholds with animated visual triggers
import {normalizeTheme} from './themes.js'

const TAU = Math.PI * 2

export function createGeometryTracker(THREE, root, mats, lean = false) {
  const geos = []
  const localMats = []
  const arcaneGroups = []
  const steampunkGroups = []
  const sideClones = []
  const trackGeo = g => { geos.push(g); return g }
  const trackMat = m => { localMats.push(m); return m }

  const makeMesh = (geo, mat, parent = root, pos = [0, 0, 0], rot = [0, 0, 0], scale = [1, 1, 1]) => {
    const m = new THREE.Mesh(geo, mat)
    m.position.set(pos[0], pos[1], pos[2])
    m.rotation.set(rot[0], rot[1], rot[2])
    m.scale.set(scale[0], scale[1], scale[2])
    m.castShadow = !lean
    m.receiveShadow = !lean
    parent.add(m)
    return m
  }

  const group = (parent = root, name = '') => {
    const g = new THREE.Group()
    if (name) g.name = name
    parent.add(g)
    return g
  }

  const arcaneOnly = (parent = root) => {
    const g = group(parent, 'arcane-only')
    arcaneGroups.push(g)
    return g
  }

  const steampunkOnly = (parent = root) => {
    const g = group(parent, 'steampunk-only')
    steampunkGroups.push(g)
    return g
  }

  const seg = n => (lean ? Math.max(5, Math.floor(n * 0.6)) : n)

  const box = (mat, size, pos, parent = root, rot = [0, 0, 0]) =>
    makeMesh(trackGeo(new THREE.BoxGeometry(size[0], size[1], size[2])), mat, parent, pos, rot)

  const cyl = (mat, rTop, rBot, h, segs, pos, parent = root, rot = [0, 0, 0]) =>
    makeMesh(trackGeo(new THREE.CylinderGeometry(rTop, rBot, h, seg(segs))), mat, parent, pos, rot)

  const sphere = (mat, r, segs, pos, parent = root, scale = [1, 1, 1]) =>
    makeMesh(trackGeo(new THREE.SphereGeometry(r, seg(segs), seg(Math.max(6, segs - 4)))), mat, parent, pos, [0, 0, 0], scale)

  const oct = (mat, r, pos, parent = root, scale = [1, 1, 1], rot = [0, 0, 0]) =>
    makeMesh(trackGeo(new THREE.OctahedronGeometry(r, 0)), mat, parent, pos, rot, scale)

  const cone = (mat, r, h, segs, pos, parent = root, rot = [0, 0, 0]) =>
    makeMesh(trackGeo(new THREE.ConeGeometry(r, h, seg(segs))), mat, parent, pos, rot)

  const torus = (mat, r, tube, segs, pos, parent = root, rot = [0, 0, 0]) =>
    makeMesh(trackGeo(new THREE.TorusGeometry(r, tube, lean ? 5 : 6, seg(segs))), mat, parent, pos, rot)

  const arch = (mat, r, tube, segs, pos, parent = root, rot = [0, 0, 0], arc = Math.PI) =>
    makeMesh(trackGeo(new THREE.TorusGeometry(r, tube, lean ? 5 : 6, seg(segs), arc)), mat, parent, pos, rot)

  /** Curved open cylinder inner wall using BackSide so orbiting behind the room never obscures the camera. */
  const wallArc = (mat, radius, height, arc, pos, parent = root, segs = 20) => {
    const geo = trackGeo(new THREE.CylinderGeometry(radius, radius, height, seg(segs), 1, true, Math.PI - arc / 2, arc))
    const m = makeMesh(geo, mat, parent, pos)
    // Callers passing shared opaque mats get BackSide via a cloned material? No — never mutate shared mat side!
    // Create a thin curved wall arc by tracking a local BackSide clone only if mat.side !== BackSide.
    if (mat.side !== THREE.BackSide && typeof mat.clone === 'function') {
      const sideMat = trackMat(mat.clone())
      sideMat.side = THREE.BackSide
      sideClones.push({src: mat, dst: sideMat})
      m.material = sideMat
    }
    return m
  }

  const setTheme = id => {
    const isArcane = normalizeTheme(id) === 'arcane'
    for (const g of arcaneGroups) g.visible = isArcane
    for (const g of steampunkGroups) g.visible = !isArcane
    for (const {src, dst} of sideClones) {
      if (src.color && dst.color) dst.color.copy(src.color)
      if ('roughness' in src && 'roughness' in dst) dst.roughness = src.roughness
      if ('metalness' in src && 'metalness' in dst) dst.metalness = src.metalness
      if (src.emissive && dst.emissive) dst.emissive.copy(src.emissive)
      if ('emissiveIntensity' in src && 'emissiveIntensity' in dst) dst.emissiveIntensity = src.emissiveIntensity
    }
  }

  let disposed = false
  return {
    mats, lean, trackGeo, trackMat, makeMesh, group, arcaneOnly, steampunkOnly,
    box, cyl, sphere, oct, cone, torus, arch, wallArc, setTheme,
    dispose() {
      if (disposed) return
      disposed = true
      for (const g of geos) g.dispose()
      for (const m of localMats) m.dispose()
    },
  }
}

/**
 * Build a sculpted 180-degree rear perimeter shell matching the concept art silhouettes.
 * Stays strictly at z <= 0 and at radius `radius` so front camera views and rear orbits stay clear.
 */
export function buildPerimeterShell(THREE, k, {
  style = 'crown_dais',
  radius = 3.1,
  height = 2.0,
  arc = Math.PI * 0.94,
  lowRail = false,
  clearArc = 0,
  parent = undefined,
} = {}) {
  const shell = k.group(parent, `shell-${style}`)
  const ag = k.arcaneOnly(shell)
  const sg = k.steampunkOnly(shell)
  const postCount = k.lean ? 5 : 7
  const pScale = clearArc > 0 ? Math.min(height, 2.4) : height
  const aStart = Math.PI - arc / 2
  const placeRing = (fn) => {
    if (clearArc > 0) {
      const postR = radius + 0.60
      const offsets = [-1.36, 1.36]
      offsets.forEach((off, idx) => {
        const a = Math.PI + off
        fn(Math.sin(a) * postR, Math.cos(a) * postR, a, idx + 1)
      })
      return
    }
    for (let i = 0; i < postCount; i++) {
      const a = aStart + (i / Math.max(1, postCount - 1)) * arc
      fn(Math.sin(a) * radius, Math.cos(a) * radius, a, i)
    }
  }

  // Base perimeter plinth arc & sculpted top cornice
  k.wallArc(k.mats.stone, radius, height * 0.42, arc, [0, height * 0.21, 0], ag, 18)
  k.wallArc(k.mats.iron, radius, height * 0.36, arc, [0, height * 0.18, 0], sg, 18)

  if (style === 'crown_dais') {
    placeRing((x, z, a, i) => {
      if (i === 0 || i === postCount - 1) return
      k.oct(k.mats.crystal, pScale * 0.11, [x, height * 0.48, z], ag, [0.55, 1.9, 0.55])
      k.cyl(k.mats.brass, pScale * 0.03, pScale * 0.04, height * 0.55, 6, [x, height * 0.3, z], sg)
      k.sphere(k.mats.gold, pScale * 0.045, 8, [x, height * 0.58, z], sg)
    })
  } else if (style === 'curved_library') {
    k.wallArc(k.mats.wood, radius + 0.04, height * 0.88, arc, [0, height * 0.44, 0], ag, 18)
    k.wallArc(k.mats.wood, radius + 0.04, height * 0.92, arc, [0, height * 0.46, 0], sg, 18)
    placeRing((x, z, _a, i) => {
      k.cyl(k.mats.wood, pScale * 0.04, pScale * 0.05, height * 0.95, 6, [x, height * 0.48, z], ag)
      k.cyl(k.mats.brass, pScale * 0.035, pScale * 0.04, height * 0.96, 6, [x, height * 0.48, z], sg)
      if (i % 2 === 1) k.sphere(k.mats.glowWarm, pScale * 0.05, 8, [x, height * 0.82, z], sg)
    })
  } else if (style === 'fortress_bastion') {
    k.wallArc(k.mats.ice, radius + 0.04, height * 0.72, arc, [0, height * 0.36, 0], ag, 18)
    k.wallArc(k.mats.stone, radius + 0.04, height * 0.78, arc, [0, height * 0.39, 0], sg, 18)
    placeRing((x, z, a, i) => {
      const tall = i % 2 === 0 ? 1.1 : 0.82
      k.cone(k.mats.ice, pScale * 0.14, height * 0.65 * tall, 5, [x, height * (0.48 + 0.25 * tall), z], ag)
      k.box(k.mats.iron, [pScale * 0.2, height * 0.22, pScale * 0.18], [x, height * 0.84, z], sg, [0, a, 0])
      if (i % 2 === 0) k.sphere(k.mats.glowWard, pScale * 0.045, 6, [x, height * 0.98, z], ag)
    })
  } else if (style === 'volcanic_foundry' || style === 'root_cavern' || style === 'catacomb_vault') {
    k.wallArc(k.mats.stone, radius + 0.04, height * 0.82, arc, [0, height * 0.41, 0], ag, 18)
    k.wallArc(k.mats.stone, radius + 0.04, height * 0.84, arc, [0, height * 0.42, 0], sg, 18)
    const glowMat = style === 'volcanic_foundry' ? k.mats.glowForge : style === 'root_cavern' ? k.mats.glowCrown : k.mats.glowWard
    placeRing((x, z, a) => {
      k.cyl(k.mats.wood, pScale * 0.075, pScale * 0.11, height * 0.92, 6, [x, height * 0.46, z], ag, [0, a, 0])
      k.box(k.mats.iron, [pScale * 0.12, height * 0.92, pScale * 0.12], [x, height * 0.46, z], sg, [0, a, 0])
      k.sphere(glowMat, pScale * 0.05, 8, [x * 0.96, height * 0.65, z * 0.96], shell)
    })
  } else {
    // studio_terrace, observatory_deck, industrial_boiler, cutaway_shaft, colosseum_carnival, amphitheater_falls, harbor_pier
    placeRing((x, z, _a, i) => {
      const mArc = (style === 'colosseum_carnival' || style === 'amphitheater_falls') ? k.mats.stone : style === 'observatory_deck' ? k.mats.brass : k.mats.wood
      const mStm = (style === 'industrial_boiler' || style === 'cutaway_shaft') ? k.mats.iron : k.mats.brass
      k.cyl(mArc, pScale * 0.042, pScale * 0.055, height * (i % 2 ? 0.56 : 0.72), 6, [x, height * 0.36, z], ag)
      k.cyl(mStm, pScale * 0.04, pScale * 0.05, height * (i % 2 ? 0.58 : 0.74), 6, [x, height * 0.37, z], sg)
      if (style === 'studio_terrace' || style === 'observatory_deck') {
        k.sphere(k.mats.gold, pScale * 0.042, 8, [x, height * 0.76, z], shell)
      }
      if (style === 'harbor_pier' || style === 'colosseum_carnival') {
        k.sphere(k.mats.glowWarm, pScale * 0.04, 6, [x, height * 0.72, z], sg)
      }
    })
  }

  // Optional low side railing hint (never rises above height * 0.18 or enters front z > 0)
  if (lowRail) {
    for (const side of [-1, 1]) {
      k.box(k.mats.brass, [0.14, 0.24, radius * 0.22], [side * radius * 0.96, 0.14, -radius * 0.18], sg)
    }
  }
  return shell
}

/**
 * Build one of the 13 named Cultural Entrance Thresholds from the Unified Spec.
 * Returns {group, trigger(), update(dt, time, state)}.
 */
export function buildCulturalEntrance(THREE, k, {
  entranceId = 'crown_aperture',
  pos = [0, 0, 0],
  rotY = 0,
  scale = 1,
  parent = undefined,
} = {}) {
  const group = k.group(parent, `entrance-${entranceId}`)
  group.position.set(pos[0], pos[1], pos[2])
  group.rotation.y = rotY
  group.scale.setScalar(scale)

  const ag = k.arcaneOnly(group)
  const sg = k.steampunkOnly(group)
  let pulse = 0
  let onUpdate = () => {}

  if (entranceId === 'crown_aperture') {
    k.arch(k.mats.gold, 0.78, 0.07, 16, [0, 0.85, 0], group)
    const blades = []
    for (let i = 0; i < 6; i++) {
      const a = (i / 6) * TAU
      const b = k.oct(k.mats.crystal, 0.14, [Math.cos(a) * 0.56, 0.85 + Math.sin(a) * 0.56, 0], ag, [0.7, 1.35, 0.35], [0, 0, a])
      const s = k.box(k.mats.brass, [0.22, 0.08, 0.05], [Math.cos(a) * 0.56, 0.85 + Math.sin(a) * 0.56, 0], sg, [0, 0, a + 0.4])
      blades.push([b, s, a])
    }
    onUpdate = (_dt, t) => {
      const open = 0.52 + pulse * 0.24 + Math.sin(t * 0.9) * 0.04
      for (const [b, s, a] of blades) {
        b.position.set(Math.cos(a) * open, 0.85 + Math.sin(a) * open, 0)
        s.position.set(Math.cos(a) * open, 0.85 + Math.sin(a) * open, 0)
      }
    }
  } else if (entranceId === 'tide_lock_shaft') {
    k.arch(k.mats.brass, 0.76, 0.09, 16, [0, 0.8, 0], group)
    k.cyl(k.mats.glass, 0.64, 0.64, 0.08, 14, [0, 0.78, -0.05], ag, [Math.PI / 2, 0, 0])
    const wheel = k.group(group, 'tide-lock-wheel')
    wheel.position.set(0, 0.78, 0.06)
    k.torus(k.mats.gold, 0.38, 0.045, 14, [0, 0, 0], wheel)
    for (let i = 0; i < 3; i++) k.box(k.mats.brass, [0.05, 0.76, 0.05], [0, 0, 0], wheel, [0, 0, i * Math.PI / 3])
    onUpdate = (dt, _t, st) => {
      wheel.rotation.z += dt * (st?.active ? 1.4 : 0.2 + pulse * 2.2)
    }
  } else if (entranceId === 'bellows_gate') {
    k.box(k.mats.stone, [0.22, 1.55, 0.32], [-0.72, 0.78, 0], group)
    k.box(k.mats.stone, [0.22, 1.55, 0.32], [0.72, 0.78, 0], group)
    k.box(k.mats.gold, [1.68, 0.2, 0.34], [0, 1.58, 0], group)
    const doorL = k.box(k.mats.iron, [0.58, 1.38, 0.14], [-0.3, 0.72, 0], group)
    const doorR = k.box(k.mats.iron, [0.58, 1.38, 0.14], [0.3, 0.72, 0], group)
    k.sphere(k.mats.glowForge, 0.12, 8, [-0.72, 1.35, 0.2], group)
    k.sphere(k.mats.glowForge, 0.12, 8, [0.72, 1.35, 0.2], group)
    onUpdate = (_dt, _t, st) => {
      const gap = (st?.active || pulse > 0.05) ? 0.56 : 0.3
      doorL.position.x = -gap
      doorR.position.x = gap
    }
  } else if (entranceId === 'owl_lintel') {
    k.box(k.mats.wood, [0.2, 1.58, 0.26], [-0.66, 0.79, 0], group)
    k.box(k.mats.wood, [0.2, 1.58, 0.26], [0.66, 0.79, 0], group)
    k.box(k.mats.brass, [1.56, 0.22, 0.28], [0, 1.62, 0], group)
    const eyeL = k.sphere(k.mats.glowWarm, 0.075, 8, [-0.14, 1.62, 0.16], group)
    const eyeR = k.sphere(k.mats.glowWarm, 0.075, 8, [0.14, 1.62, 0.16], group)
    onUpdate = (_dt, t) => {
      const s = 1 + pulse * 0.6 + Math.sin(t * 1.4) * 0.08
      eyeL.scale.setScalar(s)
      eyeR.scale.setScalar(s)
    }
  } else if (entranceId === 'catacomb_seal') {
    k.arch(k.mats.stone, 0.72, 0.16, 14, [0, 0.75, 0], group)
    const slab = k.box(k.mats.iron, [1.1, 1.25, 0.16], [0, 0.66, -0.05], group)
    k.sphere(k.mats.glowWarm, 0.11, 8, [-0.78, 0.92, 0.12], group)
    k.sphere(k.mats.glowWarm, 0.11, 8, [0.78, 0.92, 0.12], group)
    onUpdate = (_dt, _t, st) => {
      slab.position.y = (st?.active || pulse > 0.05) ? 1.15 : 0.66
    }
  } else if (entranceId === 'root_heart_iris') {
    k.torus(k.mats.wood, 0.74, 0.12, 16, [0, 0.90, 0], ag)
    k.torus(k.mats.brass, 0.74, 0.12, 16, [0, 0.90, 0], sg)
    const core = k.oct(k.mats.glowCrown, 0.22, [0, 0.90, 0], ag)
    const ring = k.torus(k.mats.iron, 0.45, 0.06, 12, [0, 0.90, 0], sg)
    onUpdate = (dt, t) => {
      core.rotation.y += dt * (0.8 + pulse * 2.5)
      core.scale.setScalar(1 + Math.sin(t * 2.2) * 0.08 + pulse * 0.25)
      ring.rotation.z -= dt * (0.6 + pulse * 2.0)
    }
  } else if (entranceId === 'bifrost_drawbridge') {
    k.box(k.mats.ice, [0.24, 1.5, 0.28], [-0.7, 0.75, 0], ag)
    k.box(k.mats.ice, [0.24, 1.5, 0.28], [0.7, 0.75, 0], ag)
    k.box(k.mats.iron, [0.24, 1.5, 0.28], [-0.7, 0.75, 0], sg)
    k.box(k.mats.iron, [0.24, 1.5, 0.28], [0.7, 0.75, 0], sg)
    const ward = k.torus(k.mats.glowWard, 0.56, 0.055, 6, [0, 0.85, 0], group)
    onUpdate = (dt) => { ward.rotation.z += dt * (0.25 + pulse * 1.8) }
  } else if (entranceId === 'storm_breaker_airlock') {
    k.torus(k.mats.iron, 0.76, 0.12, 12, [0, 0.92, 0], group)
    const coil = k.cyl(k.mats.brass, 0.06, 0.09, 0.72, 6, [0, 1.84, 0], group)
    k.sphere(k.mats.glowCool, 0.13, 8, [0, 2.24, 0], ag)
    k.sphere(k.mats.glowForge, 0.13, 8, [0, 2.24, 0], sg)
    onUpdate = (_dt, t) => { coil.rotation.y = Math.sin(t * 1.6) * 0.2 }
  } else if (entranceId === 'sunbeam_portico') {
    k.cyl(k.mats.stone, 0.12, 0.15, 1.5, 8, [-0.66, 0.75, 0], ag)
    k.cyl(k.mats.stone, 0.12, 0.15, 1.5, 8, [0.66, 0.75, 0], ag)
    k.cyl(k.mats.brass, 0.1, 0.13, 1.5, 8, [-0.66, 0.75, 0], sg)
    k.cyl(k.mats.brass, 0.1, 0.13, 1.5, 8, [0.66, 0.75, 0], sg)
    k.arch(k.mats.gold, 0.68, 0.08, 14, [0, 1.48, 0], group)
  } else if (entranceId === 'waystone_arch') {
    k.cyl(k.mats.stone, 0.16, 0.2, 1.45, 6, [-0.6, 0.72, 0], group)
    k.cyl(k.mats.stone, 0.16, 0.2, 1.45, 6, [0.6, 0.72, 0], group)
    const compass = k.oct(k.mats.gold, 0.18, [0, 1.72, 0], group)
    onUpdate = (dt) => { compass.rotation.y += dt * (0.9 + pulse * 3.0) }
  } else if (entranceId === 'triumphal_marquee') {
    k.box(k.mats.parchment, [0.28, 1.42, 0.28], [-0.68, 0.71, 0], ag)
    k.box(k.mats.parchment, [0.28, 1.42, 0.28], [0.68, 0.71, 0], ag)
    k.box(k.mats.roof, [1.66, 0.26, 0.3], [0, 1.5, 0], group)
    for (let i = -2; i <= 2; i++) k.sphere(k.mats.glowWarm, 0.065, 6, [i * 0.3, 1.38, 0.17], sg)
  } else if (entranceId === 'acoustic_shell') {
    k.arch(k.mats.gold, 0.78, 0.09, 16, [0, 0.82, 0], ag)
    k.arch(k.mats.brass, 0.78, 0.09, 16, [0, 0.82, 0], sg)
    for (let i = -1; i <= 1; i++) k.cyl(k.mats.glowNature, 0.015, 0.015, 1.25, 6, [i * 0.26, 0.96, 0], ag)
  } else {
    // harbor_pier_gate
    k.box(k.mats.wood, [0.18, 1.5, 0.2], [-0.66, 0.75, 0], group)
    k.box(k.mats.wood, [0.18, 1.5, 0.2], [0.66, 0.75, 0], group)
    k.box(k.mats.brass, [1.56, 0.16, 0.22], [0, 1.52, 0], group)
    const bell = k.cone(k.mats.gold, 0.16, 0.22, 8, [0, 1.28, 0.08], group)
    onUpdate = (_dt, t) => { bell.rotation.z = Math.sin(t * 6) * pulse * 0.45 }
  }

  return {
    group,
    trigger() { pulse = 1.0 },
    update(dt, time, state = {}) {
      if (state.frozen) return
      pulse = Math.max(0, pulse - dt * 0.85)
      onUpdate(dt, time, state)
    },
  }
}
