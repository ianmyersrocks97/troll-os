// Phase 3: Alien Wilderness Biome Props + Skyscraper Topper System.
// Ports all 12 already-designed style-specific buildings (from city-pin-b42edd3/src/world/neighborhood/houses.ts & houses2.ts)
// as clean modular Skyscraper Toppers snapped flush onto the top of City skyscraper shafts, matched to each Alien Biome's palette.
import {createMyr5Material, MYR5_SURFACE_STYLES} from './myr5-shading.js'
import {getBiomeSpec} from './biome-specs.js'

const P = Math.PI
const TOPPER_WALL = {
  glassDome: 'Rough Oak Tree Bark', cyberpunk: 'Spaceship Bulkhead', pagoda: 'Wooden Plank Flooring',
  treehouse: 'Wooden Plank Flooring', castle: 'Ashlar Cut Stone Wall', island: 'Half-Timbered Tudor Plaster',
  lighthouse: 'Ashlar Cut Stone Wall', modern: 'Cracked Concrete', mansion: 'Ashlar Cut Stone Wall',
  jukebox: 'Brushed Steel', containers: 'Riveted Hull Plating', cabin: 'Timber Log Cabin Wall',
}
const LANDMARK_SURFACE = {
  crystal_spire: 'Quartz / Crystal Cluster', mycelium_cap: 'Bioluminescent Mycelium',
  coral_arch: 'Coral Reef', slag_chimney: 'Basalt Columns',
  volt_monolith: 'Floating Monolith Surface', obelisk: 'Layered Sedimentary Rock',
}

/**
 * Builds one of the 12 already-designed style buildings in local space (feet strictly at y = 0, centered on x = 0, z = 0)
 * ready to snap onto a skyscraper shaft top. Returns {group, baseFootprint: [w, d], ticks: []}.
 */
export function buildStyleBuildingTopper(THREE, style, mats, trackGeo) {
  const g = new THREE.Group()
  g.name = `topper:${style}`
  const ticks = []
  const add = (geo, mat, x, y, z, rot = [0, 0, 0], parent = g) => {
    const m = new THREE.Mesh(trackGeo(geo), mat)
    m.position.set(x, y, z)
    m.rotation.set(rot[0], rot[1], rot[2])
    if (mat === mats.wall) m.userData.surface = TOPPER_WALL[style] ?? TOPPER_WALL.cabin
    if (mat === mats.glow && mat.emissiveIntensity > 1) m.userData.preserveTexture = true
    parent.add(m)
    return m
  }

  switch (style) {
    case 'glassDome': {
      // Geodesic Glass Dome (houses2.ts: plinth + meridian/parallel glowing ribs + inner tree)
      const R = 3.8
      add(new THREE.CylinderGeometry(R + 0.15, R + 0.25, 0.55, 16), mats.trim, 0, 0.275, 0)
      for (let i = 0; i < 6; i++) {
        add(new THREE.TorusGeometry(R, 0.08, 6, 18, P), mats.glow, 0, 0.5, 0, [0, (i * P) / 6, 0])
      }
      add(new THREE.TorusGeometry(R * 0.78, 0.08, 6, 18), mats.glow, 0, 0.5 + R * 0.58, 0, [P / 2, 0, 0])
      add(new THREE.CylinderGeometry(0.32, 0.42, 2.4, 7), mats.wall, 0, 1.7, 0)
      add(new THREE.IcosahedronGeometry(1.55, 1), mats.accent, 0, 3.1, 0).userData.surface = 'Broadleaf Forest Canopy'
      const core = add(new THREE.SphereGeometry(0.55, 10, 8), mats.glow, 0, 4.4, 0)
      ticks.push(t => { core.scale.setScalar(0.85 + 0.25 * Math.sin(t * 2.8)) })
      return {group: g, baseW: R * 2.1, baseD: R * 2.1, ticks}
    }

    case 'cyberpunk': {
      // Cyberpunk Stacked Modules + Neon Trim + Spinning Dish + Twin Beacons (houses.ts)
      add(new THREE.BoxGeometry(6.8, 2.0, 5.8), mats.wall, 0, 1.0, 0)
      add(new THREE.BoxGeometry(7.0, 0.16, 6.0), mats.glow, 0, 2.04, 0)
      add(new THREE.BoxGeometry(5.2, 1.8, 4.6), mats.trim, -0.5, 2.95, -0.2)
      add(new THREE.BoxGeometry(5.4, 0.14, 4.8), mats.accent, -0.5, 3.88, -0.2)
      add(new THREE.BoxGeometry(3.2, 1.5, 3.0), mats.wall, 0.6, 4.6, 0.2)
      add(new THREE.CylinderGeometry(0.12, 0.12, 4.2, 6), mats.trim, 1.6, 6.2, -0.8)
      add(new THREE.SphereGeometry(0.36, 8, 8), mats.glow, 1.6, 8.4, -0.8)
      const dish = add(new THREE.CylinderGeometry(1.0, 0.2, 0.35, 10), mats.accent, -1.6, 4.4, 0.9, [0.7, 0, 0])
      ticks.push(t => { dish.rotation.y = t * 0.9 })
      return {group: g, baseW: 7.2, baseD: 6.2, ticks}
    }

    case 'pagoda': {
      // 4-Tier Pagoda with Upturned Eaves & Golden Spire (houses2.ts)
      let y = 0.4
      add(new THREE.BoxGeometry(7.2, 0.4, 7.2), mats.trim, 0, 0.2, 0)
      for (let k = 0; k < 4; k++) {
        const w = 6.2 - k * 1.15
        add(new THREE.BoxGeometry(w, 1.45, w), mats.wall, 0, y + 0.72, 0)
        y += 1.45
        add(new THREE.ConeGeometry((w + 1.5) * 0.72, 0.95, 4), k % 2 ? mats.accent : mats.trim, 0, y + 0.45, 0, [0, P / 4, 0])
        y += 0.85
      }
      add(new THREE.CylinderGeometry(0.14, 0.2, 2.6, 6), mats.glow, 0, y + 1.3, 0)
      const orb = add(new THREE.SphereGeometry(0.32, 8, 8), mats.glow, 0, y + 2.75, 0)
      ticks.push(t => { orb.position.y = y + 2.75 + Math.sin(t * 2.2) * 0.14 })
      return {group: g, baseW: 7.4, baseD: 7.4, ticks}
    }

    case 'treehouse': {
      // Treehouse Observatory Dome & Canopy Crown (houses.ts)
      add(new THREE.CylinderGeometry(1.1, 1.5, 5.2, 8), mats.wall, 0, 2.6, 0).userData.surface = 'Rough Oak Tree Bark'
      add(new THREE.BoxGeometry(6.8, 0.4, 6.2), mats.trim, 0, 1.8, 0)
      add(new THREE.BoxGeometry(4.0, 2.0, 3.4), mats.wall, -1.0, 3.0, -0.4)
      add(new THREE.CylinderGeometry(1.6, 1.6, 1.8, 10), mats.accent, 1.2, 4.6, 0.2)
      add(new THREE.SphereGeometry(1.65, 10, 8, 0, P * 2, 0, P / 2), mats.glow, 1.2, 5.5, 0.2)
      add(new THREE.IcosahedronGeometry(2.6, 1), mats.accent, -0.8, 6.4, -0.4).userData.surface = 'Broadleaf Forest Canopy'
      return {group: g, baseW: 7.2, baseD: 6.6, ticks}
    }

    case 'castle': {
      // Castle Keep with 4 Corner Turrets & Spires (houses.ts)
      add(new THREE.BoxGeometry(5.6, 4.2, 5.6), mats.wall, 0, 2.1, 0)
      add(new THREE.BoxGeometry(2.2, 2.4, 2.2), mats.trim, 0, 5.4, 0)
      add(new THREE.ConeGeometry(1.75, 2.2, 4), mats.accent, 0, 7.7, 0, [0, P / 4, 0])
      for (const sx of [-1, 1]) for (const sz of [-1, 1]) {
        add(new THREE.CylinderGeometry(0.95, 1.05, 5.6, 8), mats.wall, sx * 2.9, 2.8, sz * 2.9)
        add(new THREE.ConeGeometry(1.15, 2.0, 8), mats.glow, sx * 2.9, 6.6, sz * 2.9)
      }
      return {group: g, baseW: 7.8, baseD: 7.8, ticks}
    }

    case 'island': {
      // Floating Island Crown with Cottage & Silo Spire (houses2.ts)
      const isl = new THREE.Group()
      g.add(isl)
      const addI = (geo, mat, x, y, z) => add(geo, mat, x, y, z, undefined, isl)
      addI(new THREE.CylinderGeometry(3.8, 0.9, 1.8, 8), mats.trim, 0, 0.9, 0).userData.surface = 'Jagged Cliff Face'
      addI(new THREE.CylinderGeometry(3.9, 3.8, 0.45, 8), mats.accent, 0, 1.95, 0).userData.surface = 'Short Lawn Turf'
      addI(new THREE.BoxGeometry(4.2, 2.2, 3.2), mats.wall, -0.6, 3.25, 0)
      addI(new THREE.ConeGeometry(3.2, 1.8, 4), mats.glow, -0.6, 5.25, 0)
      addI(new THREE.CylinderGeometry(0.95, 0.95, 3.6, 8), mats.trim, 2.0, 3.9, -0.5)
      addI(new THREE.ConeGeometry(1.15, 1.6, 8), mats.glow, 2.0, 6.5, -0.5)
      ticks.push(t => { isl.position.y = 0.25 + Math.sin(t * 1.1) * 0.22 })
      return {group: g, baseW: 7.8, baseD: 7.8, ticks}
    }

    case 'lighthouse': {
      // Striped Lighthouse Tower + Rotating Beacon Beam (houses.ts)
      for (let i = 0; i < 4; i++) {
        const r0 = 2.2 - i * 0.24
        add(new THREE.CylinderGeometry(r0 - 0.22, r0, 1.8, 12), i % 2 ? mats.accent : mats.wall, 0, 0.9 + i * 1.8, 0)
      }
      add(new THREE.CylinderGeometry(1.3, 1.3, 1.7, 10), mats.glow, 0, 8.05, 0)
      add(new THREE.ConeGeometry(1.75, 1.6, 12), mats.trim, 0, 9.7, 0)
      const beam = new THREE.Group()
      beam.position.set(0, 8.1, 0)
      g.add(beam)
      const arm = new THREE.Mesh(trackGeo(new THREE.BoxGeometry(16, 0.45, 0.45)), mats.glow)
      arm.userData.preserveTexture = true
      beam.add(arm)
      ticks.push(t => { beam.rotation.y = t * 1.1 })
      return {group: g, baseW: 5.4, baseD: 5.4, ticks}
    }

    case 'modern': {
      // Cantilevered Modernist Pavilion + Glowing Pergola (houses2.ts)
      add(new THREE.BoxGeometry(6.6, 2.1, 5.2), mats.wall, 0, 1.05, 0)
      add(new THREE.BoxGeometry(7.6, 1.8, 6.2), mats.trim, 0.4, 3.0, 0.3)
      add(new THREE.BoxGeometry(8.2, 0.28, 6.8), mats.glow, 0.4, 4.04, 0.3)
      add(new THREE.BoxGeometry(3.8, 1.6, 3.0), mats.wall, 1.4, 4.95, -0.8)
      add(new THREE.BoxGeometry(4.4, 0.2, 3.6), mats.accent, -1.4, 5.1, 0.4)
      return {group: g, baseW: 8.2, baseD: 6.8, ticks}
    }

    case 'mansion': {
      // Symmetric Columned Mansion + Cupola & Wings (houses.ts)
      add(new THREE.BoxGeometry(5.6, 3.4, 5.4), mats.wall, 0, 1.7, 0)
      add(new THREE.BoxGeometry(2.2, 2.6, 4.2), mats.trim, -3.6, 1.3, 0)
      add(new THREE.BoxGeometry(2.2, 2.6, 4.2), mats.trim, 3.6, 1.3, 0)
      add(new THREE.ConeGeometry(3.6, 2.1, 4), mats.accent, 0, 4.45, 0, [0, P / 4, 0])
      add(new THREE.BoxGeometry(1.8, 1.6, 1.8), mats.wall, 0, 5.5, 0)
      add(new THREE.ConeGeometry(1.5, 1.6, 4), mats.glow, 0, 7.1, 0, [0, P / 4, 0])
      return {group: g, baseW: 9.4, baseD: 5.8, ticks}
    }

    case 'jukebox': {
      // Giant Glowing Jukebox Arch + Spinning Record Crown (houses.ts)
      add(new THREE.BoxGeometry(6.0, 3.6, 4.2), mats.wall, 0, 1.8, 0)
      add(new THREE.CylinderGeometry(3.0, 3.0, 4.2, 14, 1, false, 0, P), mats.trim, 0, 3.6, 0, [P / 2, 0, -P / 2])
      add(new THREE.TorusGeometry(3.15, 0.22, 6, 18, P), mats.glow, 0, 3.6, 2.15)
      add(new THREE.TorusGeometry(2.65, 0.16, 6, 18, P), mats.accent, 0, 3.6, 2.22)
      const rec = add(new THREE.CylinderGeometry(1.4, 1.4, 0.25, 14), mats.glow, 0, 4.8, 2.25, [P / 2, 0, 0])
      ticks.push(t => { rec.rotation.y = t * 1.8 })
      return {group: g, baseW: 6.4, baseD: 4.8, ticks}
    }

    case 'containers': {
      // Cantilevered Stacked Shipping Containers + Rooftop Planters (houses.ts)
      add(new THREE.BoxGeometry(6.2, 1.8, 2.4), mats.wall, -0.4, 0.9, -1.2)
      add(new THREE.BoxGeometry(6.2, 1.8, 2.4), mats.accent, 0.4, 0.9, 1.3)
      add(new THREE.BoxGeometry(2.4, 1.8, 5.6), mats.trim, 1.4, 2.7, 0)
      add(new THREE.BoxGeometry(5.8, 1.8, 2.4), mats.glow, -0.6, 4.5, -0.3)
      return {group: g, baseW: 7.0, baseD: 5.8, ticks}
    }

    case 'cabin':
    default: {
      // Timber Gable Cabin + Stone Chimney Crown (houses2.ts)
      add(new THREE.BoxGeometry(6.0, 2.8, 4.8), mats.wall, 0, 1.4, 0)
      add(new THREE.ConeGeometry(4.4, 2.4, 4), mats.trim, 0, 4.0, 0, [0, P / 4, 0]).userData.surface = 'Wooden Shake Shingles'
      add(new THREE.BoxGeometry(1.1, 4.4, 1.1), mats.accent, 2.0, 2.8, -1.0).userData.surface = 'Rough Fieldstone Wall'
      add(new THREE.SphereGeometry(0.45, 8, 8), mats.glow, 2.0, 5.4, -1.0)
      return {group: g, baseW: 6.4, baseD: 5.2, ticks}
    }
  }
}

function buildAlienWildernessProp(THREE, kind, mats, trackGeo, idx) {
  const g = new THREE.Group()
  const add = (geo, mat, x, y, z, rot = [0, 0, 0]) => {
    const m = new THREE.Mesh(trackGeo(geo), mat)
    if (mat === mats.glow) m.userData.preserveTexture = true
    if (mat === mats.wall || (kind === 'volt_monolith' && mat === mats.trim)) m.userData.surface = LANDMARK_SURFACE[kind]
    m.position.set(x, y, z); m.rotation.set(rot[0], rot[1], rot[2]); g.add(m); return m
  }
  const h = 3.2 + (idx % 5) * 1.15
  if (kind === 'crystal_spire') {
    add(new THREE.ConeGeometry(0.85, h, 6), mats.wall, 0, h * 0.5, 0)
    add(new THREE.ConeGeometry(0.48, h * 0.65, 6), mats.glow, 0.85, h * 0.3, 0.4, [0.18, 0, -0.26])
    add(new THREE.ConeGeometry(0.42, h * 0.52, 6), mats.accent, -0.75, h * 0.24, -0.35, [-0.15, 0, 0.28])
  } else if (kind === 'mycelium_cap') {
    add(new THREE.CylinderGeometry(0.42, 0.68, h * 0.72, 8), mats.trim, 0, h * 0.36, 0)
    add(new THREE.SphereGeometry(1.6 + (idx % 3) * 0.55, 10, 7, 0, P * 2, 0, P * 0.55), mats.wall, 0, h * 0.7, 0)
    add(new THREE.TorusGeometry(1.2, 0.12, 6, 12), mats.glow, 0, h * 0.68, 0, [P / 2, 0, 0])
  } else if (kind === 'coral_arch') {
    add(new THREE.TorusGeometry(1.8 + (idx % 3) * 0.45, 0.36, 7, 14, P), mats.wall, 0, 0.2, 0)
    add(new THREE.SphereGeometry(0.42, 8, 8), mats.glow, 0, 2.2 + (idx % 3) * 0.4, 0)
  } else if (kind === 'slag_chimney') {
    add(new THREE.CylinderGeometry(0.5, 1.15, h, 7), mats.wall, 0, h * 0.5, 0)
    add(new THREE.CylinderGeometry(0.62, 0.62, 0.3, 7), mats.trim, 0, h, 0)
    add(new THREE.CylinderGeometry(0.4, 0.4, 0.16, 7), mats.glow, 0, h + 0.16, 0)
    add(new THREE.DodecahedronGeometry(0.75, 0), mats.trim, 1.2, 0.35, 0.5)
  } else if (kind === 'obelisk') {
    add(new THREE.BoxGeometry(1.9, 0.5, 1.9), mats.trim, 0, 0.25, 0)
    add(new THREE.CylinderGeometry(0.42, 0.78, h * 1.25, 4), mats.wall, 0, 0.5 + h * 0.625, 0)
    add(new THREE.ConeGeometry(0.42, 0.7, 4), mats.glow, 0, 0.85 + h * 1.25, 0)
  } else {
    // volt_monolith
    add(new THREE.BoxGeometry(1.2, h, 1.2), mats.trim, 0, h * 0.5, 0, [0, idx * 0.4, 0])
    add(new THREE.BoxGeometry(1.36, 0.22, 1.36), mats.glow, 0, h * 0.45, 0)
    add(new THREE.OctahedronGeometry(0.58, 0), mats.glow, 0, h + 0.75, 0)
  }
  return g
}

export function createBiomeLayer({THREE, parentGroup, arenaWorld, lean = false}) {
  const root = new THREE.Group()
  root.name = 'alien-biome-layer'
  parentGroup.add(root)
  let currentBiomeId = 'classic'
  let ownedGeos = []
  let activeTicks = []
  let mountedToppers = []
  let propCount = 0

  function clear() {
    while (root.children.length) root.remove(root.children[0])
    for (const g of ownedGeos) g.dispose()
    ownedGeos = []
    activeTicks = []
    mountedToppers = []
    propCount = 0
  }

  function applyBiome(biomeId) {
    clear()
    const spec = getBiomeSpec(biomeId)
    currentBiomeId = spec.id

    // Update underlying Arena terrain, water reflections & fog palette
    arenaWorld.setBiomeColors?.({
      grass: spec.terrain.grass,
      tip: spec.terrain.tip,
      soil: spec.terrain.soil,
      heat: spec.terrain.heat,
      fog: spec.sky.fog,
      low: spec.sky.low,
      high: spec.sky.high,
      glow: spec.sky.glow,
    })

    if (spec.id === 'classic') return {biome: spec.id, toppers: 0, props: 0}

    const trackGeo = g => { ownedGeos.push(g); return g }
    const cityMats = {
      wall: createMyr5Material(THREE, {surfaceId: spec.city.surfaceId, finish: spec.city.finish, primary: spec.city.primary, secondary: spec.city.secondary, accent: spec.city.accent, clarity: false, asciiMaterial: 'stone'}),
      trim: createMyr5Material(THREE, {surfaceId: MYR5_SURFACE_STYLES.mineral_slab, finish: 'brushed-metal', primary: spec.city.secondary, secondary: '#0c0b16', accent: spec.city.accent, clarity: false, asciiMaterial: 'metal'}),
      accent: createMyr5Material(THREE, {surfaceId: MYR5_SURFACE_STYLES.ceramic_gold, finish: 'pearl', primary: spec.city.accent, secondary: spec.city.secondary, accent: '#ffffff', clarity: false, asciiMaterial: 'metal'}),
      glow: createMyr5Material(THREE, {surfaceId: MYR5_SURFACE_STYLES.machined_circuit, finish: 'glaze', primary: spec.city.glow, secondary: spec.city.primary, accent: spec.city.glow, emissiveIntensity: 1.45, clarity: false, asciiMaterial: 'metal'}),
    }
    const wildMats = {
      wall: createMyr5Material(THREE, {surfaceId: spec.wilderness.surfaceId, finish: spec.wilderness.finish, primary: spec.wilderness.primary, secondary: spec.wilderness.secondary, accent: spec.wilderness.accent, clarity: false, asciiMaterial: 'foliage'}),
      trim: createMyr5Material(THREE, {surfaceId: MYR5_SURFACE_STYLES.mineral_slab, finish: 'matte', primary: spec.wilderness.secondary, secondary: '#090910', accent: spec.wilderness.accent, clarity: false, asciiMaterial: 'stone'}),
      accent: createMyr5Material(THREE, {surfaceId: MYR5_SURFACE_STYLES.abyssal_pearl, finish: 'pearl', primary: spec.wilderness.accent, secondary: spec.wilderness.secondary, accent: '#ffffff', clarity: false, asciiMaterial: 'foliage'}),
      glow: createMyr5Material(THREE, {surfaceId: MYR5_SURFACE_STYLES.amethyst_facet, finish: 'glitter', primary: spec.wilderness.accent, secondary: spec.wilderness.primary, accent: spec.wilderness.accent, emissiveIntensity: 1.35, clarity: false, asciiMaterial: 'metal'}),
    }

    // 1. Mount Biome-Matched Style Building Toppers flush onto every City Skyscraper Shaft!
    const towers = arenaWorld.getCitySkyscrapers?.() ?? []
    const styles = spec.city.topperStyles
    if (styles.length) {
      towers.forEach((tw, idx) => {
        const style = styles[idx % styles.length]
        const built = buildStyleBuildingTopper(THREE, style, cityMats, trackGeo)
        const sx = (tw.w * 0.96) / Math.max(1, built.baseW)
        const sz = (tw.d * 0.96) / Math.max(1, built.baseD)
        const s = Math.max(0.45, Math.min(1.65, Math.min(sx, sz)))
        built.group.scale.setScalar(s)
        built.group.position.set(tw.cx, tw.topY - 0.08, tw.cz)
        built.group.rotation.y = (idx % 4) * (P / 2)
        built.group.traverse(o => { if (o.isMesh) { o.castShadow = !lean; o.receiveShadow = !lean } })
        root.add(built.group)
        mountedToppers.push({group: built.group, tower: tw, style, scale: s})
        activeTicks.push(...built.ticks)
      })
    }

    // 2. Populate paired Alien Wilderness Flora & Landmarks across Townie Meadow (strictly outside Voxel Base cutout)
    const count = lean ? Math.ceil(spec.wilderness.propCount * 0.6) : spec.wilderness.propCount
    for (let i = 0; i < count; i++) {
      const ang = i * 2.39996 // golden angle spiral in wilderness clearing
      const rad = 12 + (i / count) * 44
      const ax = 48 + Math.cos(ang) * rad * 0.95
      const az = -14 + Math.sin(ang) * rad * 0.85
      // Keep clear of Voxel Base cutout [-22..42, 20..84] & Pond (62, 34)
      if (ax >= -24 && ax <= 44 && az >= 18 && az <= 86) continue
      if (Math.hypot(ax - 62, az - 34) < 15) continue
      if (ax < -16 || ax > 105 || az < -85 || az > 78) continue
      const prop = buildAlienWildernessProp(THREE, spec.wilderness.propKind, wildMats, trackGeo, i)
      prop.position.set(ax, arenaWorld.ground(ax, az) - 0.1, az)
      prop.rotation.y = ang
      prop.traverse(o => { if (o.isMesh) { o.castShadow = !lean; o.receiveShadow = !lean } })
      root.add(prop)
      propCount++
    }

    return {biome: spec.id, toppers: mountedToppers.length, props: propCount}
  }

  return {
    root,
    get biomeId() { return currentBiomeId },
    get mountedToppers() { return mountedToppers },
    applyBiome,
    update(t) {
      for (const fn of activeTicks) fn(t)
      // Hide a skyscraper's topper if the building beneath it has been collapsed by a spell
      if (mountedToppers.length && arenaWorld.pieces?.state) {
        for (const item of mountedToppers) {
          const idx = item.tower.sampleIdx
          item.group.visible = idx === undefined ? true : arenaWorld.pieces.state[idx] === 0
        }
      }
    },
    dispose() {
      clear()
      root.removeFromParent()
    },
  }
}
