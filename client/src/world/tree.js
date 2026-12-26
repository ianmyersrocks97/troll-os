// Level 0, the World Tree: 5 vertical strata + central spine, 13 stylized dual-theme OS zones,
// 24 rigged Pantheon avatars, spiral staircase, diegetic data-flow conduits, and spline camera rig.
import {THREE, detail, createPlace, setPlaceSky} from './stage.js'
import {GODS, PANTHEON_ROSTER, loadGod, colourOf} from './gods.js'
import {ZONES, ZONE_BY_ID, OVERVIEW_CAMERA, getZoneForGod, seatPositionForGod} from './zones.js'
import {THEMES, DEFAULT_THEME, normalizeTheme, applyPlaceLighting} from './themes.js'
import {createThemeMaterials, buildZoneDioramaPlatform} from './landmarks.js'
import {buildConnectors} from './connectors.js'
import {createGodInteractionController} from './god-interaction.js'
import {createAmbientBugs} from './sandbox/ambient-critters.js'
import {createClothSystem} from './sandbox/cloth.js'
import {createPrintedAir} from './sandbox/printed-air.js'
import {PRINT} from './sandbox/printed-body.js'
import {tagAsciiMaterial} from '../../../scaffold/interface/genesis/arena/realm-ascii-shader.mjs'
import {SANDBOX_PORTAL_POS, upgradeTreeSkyToCosmos, buildCyberTreeArchitecture} from './cyber-tree.js'

const V = (x, y, z) => new THREE.Vector3(x, y, z)
export const SEATS = (() => {
  const seats = {}
  for (const g of GODS) {
    const [x, y, z] = seatPositionForGod(g)
    seats[g] = V(x, y, z)
  }
  return Object.freeze(seats)
})()

function limb(path, r0, r1, rough, segments = 26, sides = 10) {
  const g = new THREE.TubeGeometry(path, segments, 1, sides, false), p = g.attributes.position, c = V(), v = V()
  for (let i = 0; i <= segments; i++) {
    path.getPointAt(i / segments, c)
    const r = r0 + (r1 - r0) * Math.pow(i / segments, 0.8)
    for (let j = 0; j <= sides; j++) {
      const n = i * (sides + 1) + j
      v.fromBufferAttribute(p, n).sub(c)
      const a = j / sides * Math.PI * 2
      v.multiplyScalar(r * (1 + rough * (Math.sin(a * 3 + i * 0.35) * 0.5 + Math.sin(a * 7 - i * 0.6) * 0.3))).add(c)
      p.setXYZ(n, v.x, v.y, v.z)
    }
  }
  g.computeVertexNormals()
  return g
}

function tintLeaves(leaves, theme, tips, rand, isSteampunk = false) {
  const c = new THREE.Color()
  const count = leaves.count
  for (let i = 0; i < count; i++) {
    const t = tips[i % tips.length]
    const cyberSide = t.x > 2.2
    if (cyberSide) {
      // Right cybernetic-steampunk boughs carry luminous cyan crystal leaves (or warm copper-gold in Steampunk)
      const hue = isSteampunk ? 0.08 + rand() * 0.06 : 0.51 + rand() * 0.06
      c.setHSL(hue, isSteampunk ? 0.72 : 0.88, isSteampunk ? 0.50 + rand() * 0.16 : 0.56 + rand() * 0.20)
    } else {
      const crownTint = t.y > 23 && rand() < 0.28
      const hue = crownTint ? theme.foliageGoldHue : theme.foliageHueBase + rand() * theme.foliageHueSpan
      c.setHSL(hue, theme.foliageSat + 0.08, theme.foliageLight + rand() * 0.18)
    }
    leaves.setColorAt(i, c)
  }
  if (leaves.instanceColor) leaves.instanceColor.needsUpdate = true
}

function buildSkyAirship(mats, pos, scale = 1, trackGeo = g => g) {
  const ship = new THREE.Group()
  ship.position.set(pos[0], pos[1], pos[2])
  ship.scale.setScalar(scale)
  const hull = new THREE.Mesh(trackGeo(new THREE.SphereGeometry(1.4, 14, 10)), mats.parchment)
  hull.scale.set(2.05, 0.82, 0.82)
  const keel = new THREE.Mesh(trackGeo(new THREE.BoxGeometry(1.5, 0.38, 0.55)), mats.wood)
  keel.position.set(0, -1.35, 0)
  const fin = new THREE.Mesh(trackGeo(new THREE.BoxGeometry(0.9, 0.9, 0.08)), mats.roof)
  fin.position.set(-2.55, 0.1, 0)
  const band = new THREE.Mesh(trackGeo(new THREE.TorusGeometry(1.16, 0.08, 6, 20)), mats.brass)
  band.rotation.y = Math.PI / 2
  ship.add(hull, keel, fin, band)
  return ship
}

const ASCII_TREE_SKIES = Object.freeze({
  arcane: ['#02030a', '#070618', '#15102d', '#4d356b'],
  steampunk: ['#070503', '#120c08', '#24180f', '#6b4728'],
})

export function createTree({lean, onLoaded, initialTheme = DEFAULT_THEME}) {
  const place = createPlace('tree', lean), {scene} = place, uTime = place.time, uCalm = {value: 1}
  const treeGeos = [], treeMats = []
  const trackGeo = g => { treeGeos.push(g); return g }
  const trackMat = m => { treeMats.push(m); return m }
  let currentTheme = normalizeTheme(initialTheme)
  let asciiMode = true
  const themeCfg = () => THEMES[currentTheme]
  const applyTreeSky = () => {
    const cfg = themeCfg()
    if (asciiMode) setPlaceSky(place, ASCII_TREE_SKIES[currentTheme] ?? ASCII_TREE_SKIES.arcane, 0.0018)
    else setPlaceSky(place, cfg.sky, Math.min(cfg.fogDensity, 0.0016))
  }
  applyTreeSky()
  applyPlaceLighting(place, currentTheme)
  const cosmos = upgradeTreeSkyToCosmos({THREE, place, uCalm, lean})

  const mats = createThemeMaterials(THREE, currentTheme)
  const uSap = {value: new THREE.Color(themeCfg().barkSap)}
  const uBarkTheme = {value: currentTheme === 'steampunk' ? 1 : 0}
  const bark = detail(new THREE.MeshStandardMaterial({
    color: themeCfg().bark,
    roughness: 0.78,
    metalness: 0.08,
  }), {
    uniforms: {uTime, uSap, uBarkTheme},
    fragment: `
float ridge=vnoise(vec2(atan(vAt.z,vAt.x)*9.,vAt.y*.55)+fbm(vAt.xy*1.3)*1.6),fine=vnoise(vAt.xy*7.+vAt.z*5.);
float cyber=smoothstep(-.25,1.25,vAt.x);
float grain=smoothstep(.16,.84,ridge);
vec3 warmBark=mix(vec3(.42,.23,.12),vec3(.74,.44,.22),grain)*(.84+.32*fine);
warmBark=mix(warmBark,vec3(.30,.40,.20),smoothstep(.60,.88,fbm(vAt.xz*.9+vAt.y*.4))*.30*(1.-uBarkTheme*.65));
vec3 rightMetal=mix(
  mix(vec3(.40,.49,.60),vec3(.72,.48,.30),smoothstep(.34,.76,ridge)),
  mix(vec3(.48,.42,.38),vec3(.78,.56,.28),smoothstep(.34,.76,ridge)),
  uBarkTheme
)*(.85+.30*fine);
diffuseColor.rgb=mix(warmBark,rightMetal,cyber*.84);
vec3 vDir=normalize(vViewPosition);
float rim=pow(1.-max(dot(normalize(normal),vDir),0.),2.0);
float front=max(dot(normalize(normal),normalize(vec3(.12,.34,.93))),0.);
totalEmissiveRadiance+=diffuseColor.rgb*(.13+.14*front+.22*rim);
float vein=smoothstep(.045,.0,abs(ridge-.32))*smoothstep(.42,.72,fbm(vAt.xy*.6+3.));
float circuit=smoothstep(.045,.0,abs(fract(vAt.y*.85+floor(vAt.x*2.2)*.17)-.5))*step(.52,vnoise(floor(vAt.xy*2.4)));
vec3 orgGlow=vec3(.58,.32,.86)*vein*(.55+.35*sin(vAt.y*1.4-uTime*1.6));
vec3 cybGlow=uSap*(vein*.55+circuit*.55)*(.6+.35*sin(vAt.y*2.1-uTime*2.2));
totalEmissiveRadiance+=mix(orgGlow,cybGlow,cyber)*.62;`,
  })

  // Fixed Level 0 accent PointLights (constant count = 3 across all theme swaps).
  const ac = themeCfg().accentLights
  const crownLight = new THREE.PointLight(ac.crown.color, ac.crown.intensity, ac.crown.distance)
  crownLight.position.set(0, 23.0, 2.2)
  const spineLight = new THREE.PointLight(ac.spine.color, ac.spine.intensity, ac.spine.distance)
  spineLight.position.set(0, 10.6, 4.8)
  const coreLight = new THREE.PointLight(ac.core.color, ac.core.intensity, ac.core.distance)
  coreLight.position.set(0, -1.6, 4.0)
  scene.add(crownLight, spineLight, coreLight)

  // Sculpted central trunk, sweeping branches, and arched taproots framing the subterranean vaults.
  const parts = new THREE.Group()
  parts.name = 'tree-skeleton'
  const addLimb = g => { const m = new THREE.Mesh(trackGeo(g), bark); m.castShadow = m.receiveShadow = !lean; parts.add(m) }
  scene.add(parts)

  // Central trunk rooted down into the computer plasma core (y = -5.4 .. 20.8)
  addLimb(limb(new THREE.CatmullRomCurve3([V(0, -5.4, -0.4), V(-0.15, -1.2, -0.4), V(0.35, 3.8, -0.35), V(-0.35, 9.5, -0.65), V(0.25, 15.2, -0.45), V(0, 20.8, -0.25)]), 3.35, 1.42, 0.2, 72, lean ? 18 : 32))

  // Flared roots arching neatly over Backup (L), Kernel (C), and Terminal (R) caverns.
  const rootPaths = [
    [V(-1.4, 2.6, 0.2), V(-3.8, 0.5, 0.6), V(-6.4, -1.1, 1.0), V(-11.2, -4.6, 1.4)],
    [V(-0.8, 2.2, 0.4), V(-2.2, 0.2, 0.7), V(-3.6, -1.4, 0.8), V(-4.2, -4.8, 1.0)],
    [V(0.8, 2.2, 0.4), V(2.2, 0.2, 0.7), V(3.6, -1.4, 0.8), V(4.2, -4.8, 1.0)],
    [V(1.4, 2.6, 0.2), V(3.8, 0.5, 0.6), V(6.4, -1.1, 1.0), V(11.2, -4.6, 1.4)],
    [V(0, 1.8, -1.4), V(0.4, -0.8, -2.5), V(0, -2.8, -3.2), V(0, -6.2, -2.8)],
  ]
  for (const pts of rootPaths) addLimb(limb(new THREE.CatmullRomCurve3(pts), 1.08, 0.28, 0.22, 22, lean ? 7 : 10))

  // Main supporting boughs reaching every upper/mid platform + lush secondary side twigs.
  const tips = []
  for (const z of ZONES) {
    if (z.stratum < 1 || z.id === 'file_system' || z.id === 'hive_ai') continue
    const sx = z.pos[0] > 0 ? 1.4 : -1.4
    const from = V(sx, z.pos[1] - 2.3, -0.3)
    const mid = V(z.pos[0] * 0.48, z.pos[1] - 1.1, z.pos[2] * 0.55)
    const to = V(z.pos[0] * 0.92, z.pos[1] - 0.15, z.pos[2] - 0.2)
    addLimb(limb(new THREE.CatmullRomCurve3([from, mid, to]), 0.88, 0.26, 0.18, 20, lean ? 7 : 9))
    // Outward sweeping tree-limb extension behind & beyond each platform for full natural tree silhouette
    const outTip = V(z.pos[0] * 1.38, z.pos[1] + 2.4 + z.stratum * 0.45, z.pos[2] - 2.4)
    addLimb(limb(new THREE.CatmullRomCurve3([mid, V(z.pos[0] * 1.08, z.pos[1] + 0.9, z.pos[2] - 1.4), outTip]), 0.44, 0.12, 0.16, 14, 7))
    tips.push(outTip, V(z.pos[0] * 1.20, z.pos[1] + 2.9, z.pos[2] - 1.8))
  }
  // Grand sweeping upper canopy crown: 14 primary arching boughs + 14 forked upper twigs framing the cosmic sky
  for (let i = 0; i < 14; i++) {
    const u = i / 13
    const a = Math.PI * 0.42 + u * Math.PI * 1.16 // wide overarching tree crown fan strictly behind & above the Crown dais
    const r = 9.2 + (i % 3) * 3.2
    const yEnd = 22.8 + Math.sin(u * Math.PI) * 3.8 + (i % 2) * 1.0
    const start = V(Math.sin(a) * 1.2, 18.8 + (i % 2) * 0.8, -1.1)
    const mid = V(Math.sin(a) * r * 0.54, 21.4 + Math.sin(u * Math.PI) * 2.0, Math.cos(a) * r * 0.34 - 2.1)
    const end = V(Math.sin(a) * r, yEnd, Math.cos(a) * r * 0.50 - 3.0)
    addLimb(limb(new THREE.CatmullRomCurve3([start, mid, end]), 0.84, 0.14, 0.18, 20, lean ? 7 : 9))
    tips.push(end)
    // Secondary forked sub-branch arching wider & higher so branches read clearly against the stars
    const forkAng = a + (i % 2 ? 0.22 : -0.22)
    const forkR = r + 3.2 + (i % 2) * 1.5
    const forkEnd = V(Math.sin(forkAng) * forkR, yEnd + 1.5 + (i % 3) * 0.5, Math.cos(forkAng) * forkR * 0.46 - 3.4)
    addLimb(limb(new THREE.CatmullRomCurve3([mid, V((mid.x + forkEnd.x) * 0.52, (mid.y + forkEnd.y) * 0.54, (mid.z + forkEnd.z) * 0.5), forkEnd]), 0.44, 0.08, 0.15, 14, 6))
    tips.push(forkEnd)
  }
  for (let i = 0; i < 24; i++) {
    const a = Math.PI * 0.40 + (i / 23) * Math.PI * 1.20
    const r = 5.2 + (i % 4) * 3.2
    tips.push(V(Math.sin(a) * r, 23.6 + Math.sin((i / 23) * Math.PI) * 3.4 + Math.cos(i * 1.7) * 1.1 - r * 0.06, Math.cos(a) * r * 0.46 - 3.3))
  }

  // Instanced lush dual-nature canopy foliage (living emerald/gold left, holographic cyan right), re-tinted on theme swap.
  const blade = new THREE.PlaneGeometry(0.54, 0.80, 1, 2)
  {
    const p = blade.attributes.position
    for (let i = 0; i < p.count; i++) {
      p.setXYZ(i, p.getX(i) * (Math.abs(p.getY(i)) < 0.14 ? 1 : 0.26), p.getY(i), Math.abs(p.getY(i)) < 0.14 ? 0.09 : 0)
    }
    blade.computeVertexNormals()
  }
  const N = lean ? 4400 : 13200
  const leaves = new THREE.InstancedMesh(blade, tagAsciiMaterial(detail(new THREE.MeshStandardMaterial({side: THREE.DoubleSide, roughness: 0.68}), {
    uniforms: {uTime, uCalm},
    vertex: `float w=sin(uTime*1.3+vAt.x*.8+vAt.y*1.1)*.06*uCalm;transformed.x+=w;`,
    fragment: `float mid=smoothstep(.02,.0,abs(vIn.x));float cy=smoothstep(1.6,4.2,vAt.x);diffuseColor.rgb*=.74+.52*vnoise(vAt.xy*3.)-mid*.18;totalEmissiveRadiance+=diffuseColor.rgb*mix(.18,.58,cy);`,
  }), 'foliage'), N)
  const leafObj = new THREE.Object3D()
  const makeRng = seed => { let s = seed; return () => (s = s * 16807 % 2147483647) / 2147483647 }
  const rng = makeRng(17)
  for (let i = 0; i < N; i++) {
    const t = tips[i % tips.length]
    const r = (t.y > 21 ? 2.45 : 1.65) * Math.cbrt(rng())
    const a = rng() * 6.283, b = Math.acos(2 * rng() - 1)
    leafObj.position.set(t.x + Math.sin(b) * Math.sin(a) * r, t.y + Math.cos(b) * r * 0.56, t.z + Math.sin(b) * Math.cos(a) * r)
    leafObj.rotation.set(rng() * 6, rng() * 6, rng() * 6)
    leafObj.scale.setScalar(0.70 + rng() * 0.88)
    leafObj.updateMatrix()
    leaves.setMatrixAt(i, leafObj.matrix)
  }
  tintLeaves(leaves, themeCfg(), tips, makeRng(91), currentTheme === 'steampunk')
  leaves.castShadow = !lean
  leaves.frustumCulled = false
  scene.add(leaves)

  // Cybernetic-steampunk chassis armor, deep computer-connected motherboard roots extending below the screen, and central Fun Realm sandbox portal
  const cyber = buildCyberTreeArchitecture({THREE, scene, mats, zones: ZONES, uTime, lean})
  cyber.setTheme(currentTheme)

  // Subtle deep-space stardust mist (no opaque water pools or sky cloud blobs obscuring the rotating cosmic starfield & cyber roots)
  const air = createPrintedAir({THREE, scene, time: uTime, sky: place.skyUniforms, lean,
    pools: [], clouds: false,
    mist: {centre: [0, -3.5, -2], box: [36, 7, 20], count: 14000, colour: '#251e4c', lit: '#6d68ba', dense: .18, wind: [.18, .04], scale: .14, bare: .52}})
  const airLamps = () => air.lamps([crownLight, spineLight, coreLight].map(l => ({x: l.position.x, y: l.position.y, z: l.position.z, power: .7, colour: l.color})))
  airLamps()

  // Ambient glowing winged bugs drifting around the World Tree canopy & cosmos
  const treeBugs = createAmbientBugs({
    THREE, scene, count: 52, lean,
    zones: [
      {cx: 0, cz: 0, rx: 16, rz: 10, yMin: 1.0, yMax: 24.0},
      {cx: 0, cz: -4, rx: 14, rz: 5, yMin: -4.0, yMax: 3.5},
    ],
    ground: () => -6,
    primary: '#7ff5e0', accent: '#ffd580',
  })

  // Individual cyber-iron vault pedestals & root arches framing Backup, Kernel, and Terminal caverns
  // (keeps spaces between the roots completely open so the central plasma core & descending computer cables shine through)
  for (const vx of [-8.8, 0, 8.8]) {
    const pedestal = new THREE.Mesh(trackGeo(new THREE.CylinderGeometry(3.35, 3.65, 0.36, 18)), mats.iron)
    pedestal.position.set(vx, -4.25, 0.2)
    pedestal.receiveShadow = !lean
    scene.add(pedestal)
    const vaultArch = new THREE.Mesh(trackGeo(new THREE.TorusGeometry(3.45, 0.26, 6, lean ? 12 : 18, Math.PI)), bark)
    vaultArch.position.set(vx, -3.2, -0.15)
    scene.add(vaultArch)
  }

  // Upper front-facing cutaway trunk core (File System, strictly above Poseidon & well clear of the central Fun Realm sandbox portal)
  const recess = new THREE.Mesh(trackGeo(new THREE.BoxGeometry(2.15, 5.4, 0.42)), mats.iron)
  recess.position.set(0, 15.2, 1.05)
  scene.add(recess)
  const drawerGeo = trackGeo(new THREE.BoxGeometry(0.44, 0.32, 0.14))
  const drawerPos = []
  for (let r = 0; r < 4; r++) {
    const y = 13.0 + r * 1.24
    for (let c = 0; c < 3; c++) drawerPos.push([(c - 1) * 0.58, y, 1.28])
  }
  const drawers = new THREE.InstancedMesh(drawerGeo, mats.wood, drawerPos.length)
  const drawerMat = new THREE.Object3D()
  drawerPos.forEach(([x, y, z], i) => {
    drawerMat.position.set(x, y, z)
    drawerMat.rotation.set(0, 0, 0)
    drawerMat.scale.setScalar(1)
    drawerMat.updateMatrix()
    drawers.setMatrixAt(i, drawerMat.matrix)
  })
  drawers.instanceMatrix.needsUpdate = true
  scene.add(drawers)
  for (const ly of [13.4, 17.2]) {
    const lantern = new THREE.Mesh(trackGeo(new THREE.SphereGeometry(0.16, 8, 6)), mats.glowWarm)
    lantern.position.set(ly < 15 ? -0.88 : 0.88, ly, 1.56)
    scene.add(lantern)
  }

  // Theme-exclusive sky atmosphere groups
  const arcaneSky = new THREE.Group()
  arcaneSky.name = 'arcane-sky-fx'
  const starGeo = new THREE.OctahedronGeometry(0.14, 0)
  const stars = new THREE.InstancedMesh(starGeo, new THREE.MeshBasicMaterial({color: '#e8f4ff', toneMapped: false}), 64)
  const srng = makeRng(42)
  for (let i = 0; i < 64; i++) {
    leafObj.position.set((srng() - 0.5) * 48, 8 + srng() * 24, -10 - srng() * 14)
    leafObj.rotation.set(0, 0, 0)
    leafObj.scale.setScalar(0.55 + srng() * 1.1)
    leafObj.updateMatrix()
    stars.setMatrixAt(i, leafObj.matrix)
  }
  stars.instanceMatrix.needsUpdate = true
  arcaneSky.add(stars)
  scene.add(arcaneSky)

  const steampunkSky = new THREE.Group()
  steampunkSky.name = 'steampunk-sky-ships'
  const airships = [
    buildSkyAirship(mats, [-14.5, 22.8, -4.5], 0.92, trackGeo),
    buildSkyAirship(mats, [15.5, 21.2, -5.8], 1.15, trackGeo),
    buildSkyAirship(mats, [-12.0, 2.9, -6.5], 0.65, trackGeo),
  ]
  for (const s of airships) steampunkSky.add(s)
  steampunkSky.visible = currentTheme === 'steampunk'
  arcaneSky.visible = currentTheme === 'arcane'
  scene.add(steampunkSky)

  // Mount all 13 stylized dual-theme zone diorama platforms
  const zoneControllers = new Map()
  const zoneHitMeshes = []
  for (const zone of ZONES) {
    const ctrl = buildZoneDioramaPlatform(THREE, zone, mats, {lean})
    zoneControllers.set(zone.id, ctrl)
    zoneHitMeshes.push(ctrl.hitMesh)
    scene.add(ctrl.group)
  }
  // A banner hangs from the front edge of every platform and swings when something happens there.
  const cloth = createClothSystem({THREE, scene, lean}), banners = new Map(ZONES.filter(z => z.pos[1] > 1.5).map((zone, i) => [zone.id, cloth.addBanner({x: zone.pos[0], y: zone.pos[1] - .12, z: zone.pos[2] + zone.radius * .98, width: 1.25, height: 2, colour: ['#8a1a26', '#2a4a7c', '#4c3270', '#235a50', '#86602a'][i % 5]})]))

  // Mount spiral staircase, branch walkways, and 15 pulsing data-flow conduits
  const connectors = buildConnectors(THREE, {mats, initialTheme: currentTheme, lean})
  scene.add(connectors.group)

  // Mount 24 rigged Pantheon 3D avatars + 4-state GodInteractionControllers
  const gods = new Map()
  const interactions = new Map(GODS.map(g => [g, createGodInteractionController(g)]))
  const halo = new THREE.TorusGeometry(0.68, 0.035, 6, 32).rotateX(Math.PI / 2)
  const rings = new Map()
  const godHits = []
  const godHitGeo = trackGeo(new THREE.CylinderGeometry(0.68, 0.68, 2.1, 6))
  const godHitMat = trackMat(new THREE.MeshBasicMaterial({visible: false}))
  for (const g of GODS) {
    const m = new THREE.Mesh(halo, trackMat(new THREE.MeshBasicMaterial({color: colourOf(g)})))
    m.position.copy(SEATS[g]).y += 0.06
    scene.add(m)
    rings.set(g, m)
    const hit = new THREE.Mesh(godHitGeo, godHitMat)
    hit.position.copy(SEATS[g]).y += 1.05
    hit.userData.god = g
    hit.userData.zone = getZoneForGod(g)?.id ?? null
    scene.add(hit)
    godHits.push(hit)
  }

  ;(async () => {
    for (const g of [...GODS].sort((a, b) => SEATS[b].z - SEATS[a].z)) {
      try {
        const actor = await loadGod(g, lean), s = SEATS[g]
        actor.root.position.set(s.x, s.y + 0.02, s.z)
        actor.root.rotation.y = Math.atan2(s.x * 0.25, 4.0)
        actor.pose(0.01, 'sit')
        scene.add(actor.root)
        gods.set(g, actor)
      } catch (e) {
        console.warn('No body for', g, e.message)
      }
      await new Promise(r => setTimeout(r, 16))
    }
    onLoaded?.()
  })()

  // Parcel handoffs
  const box = new THREE.BoxGeometry(0.36, 0.36, 0.36)
  const parcels = []
  const sparks = new THREE.InstancedMesh(new THREE.OctahedronGeometry(0.055), new THREE.MeshBasicMaterial({color: '#ffe6a8'}), 160)
  sparks.frustumCulled = false
  sparks.count = 0
  scene.add(sparks)

  // Smooth cubic-eased spline camera rig
  const eye = {
    yaw: OVERVIEW_CAMERA.yaw,
    pitch: OVERVIEW_CAMERA.pitch,
    far: OVERVIEW_CAMERA.far,
    target: V(...OVERVIEW_CAMERA.target),
  }
  const now = {
    yaw: OVERVIEW_CAMERA.yaw,
    pitch: OVERVIEW_CAMERA.pitch,
    far: OVERVIEW_CAMERA.far + 8,
    target: V(...OVERVIEW_CAMERA.target),
  }
  let flight = null
  let activeZoneId = null
  let hoveredZoneId = null
  const ray = new THREE.Raycaster()

  function startFlight(goal) {
    flight = {
      t: 0,
      dur: 0.85,
      fromYaw: now.yaw,
      fromPitch: now.pitch,
      fromFar: now.far,
      fromTarget: now.target.clone(),
      toYaw: goal.yaw,
      toPitch: goal.pitch,
      toFar: goal.far,
      toTarget: V(...goal.target),
    }
    eye.yaw = goal.yaw
    eye.pitch = goal.pitch
    eye.far = goal.far
    eye.target.set(goal.target[0], goal.target[1], goal.target[2])
  }

  function setActiveZone(zoneId) {
    activeZoneId = zoneId && ZONE_BY_ID[zoneId] ? zoneId : null
    for (const [id, ctrl] of zoneControllers) ctrl.setActive(id === activeZoneId)
  }

  function focusZone(zoneId) {
    const zone = ZONE_BY_ID[zoneId]
    if (!zone) return null
    setActiveZone(zoneId)
    startFlight(zone.cameraFocus)
    return zone
  }

  function whole() {
    setActiveZone(null)
    startFlight(OVERVIEW_CAMERA)
  }

  function look(god) {
    const s = SEATS[god]
    if (!s) return
    const z = getZoneForGod(god)
    setActiveZone(z?.id ?? null)
    startFlight({
      yaw: Math.atan2(s.x * 0.25, 6),
      pitch: 0.1,
      far: 6.2,
      target: [s.x, s.y + 1.0, s.z],
    })
  }

  function setTheme(themeId) {
    const clean = normalizeTheme(themeId)
    if (clean === currentTheme) return clean
    currentTheme = clean
    const cfg = themeCfg()
    applyTreeSky()
    applyPlaceLighting(place, clean)
    cosmos.setTheme(clean)
    bark.color.set(cfg.bark)
    bark.roughness = clean === 'steampunk' ? 0.66 : 0.78
    uSap.value.set(cfg.barkSap)
    uBarkTheme.value = clean === 'steampunk' ? 1 : 0
    crownLight.color.set(cfg.accentLights.crown.color)
    crownLight.intensity = cfg.accentLights.crown.intensity
    spineLight.color.set(cfg.accentLights.spine.color)
    spineLight.intensity = cfg.accentLights.spine.intensity
    coreLight.color.set(cfg.accentLights.core.color)
    coreLight.intensity = cfg.accentLights.core.intensity
    mats.applyTheme(clean)
    tintLeaves(leaves, cfg, tips, makeRng(91), clean === 'steampunk')
    cyber.setTheme(clean)
    arcaneSky.visible = clean === 'arcane'
    steampunkSky.visible = clean === 'steampunk'
    for (const ctrl of zoneControllers.values()) ctrl.setTheme(clean)
    connectors.setTheme(clean)
    return clean
  }

  function triggerZoneAction(zoneId, action) {
    const b = banners.get(zoneId), z = ZONE_BY_ID[zoneId]; if (z) air.stir(z.pos[0], z.pos[2], 2); if (b) cloth.impulse({x: b.centre.x, y: b.centre.y, z: b.centre.z - .8}, 2.5, 7)
    const ctrl = zoneControllers.get(zoneId)
    const zone = ZONE_BY_ID[zoneId]
    if (!ctrl || !zone) return false
    const act = action ?? zone.hook.action
    ctrl.trigger(act)
    for (const g of zone.gods) interactions.get(g)?.triggerHandoff(zoneId)
    const accent = zone.lighting[currentTheme]
    if (zoneId === 'terminal') {
      connectors.pulse('terminal', 'kernel', '#ff7020')
      connectors.pulse('kernel', 'telemetry', '#ff9944')
      connectors.pulse('telemetry', 'hive_ai', '#ffd878')
    } else if (zoneId === 'kernel') {
      connectors.pulse('kernel', 'telemetry', accent)
      connectors.pulse('kernel', 'file_system', accent)
      connectors.pulse('telemetry', 'hive_ai', accent)
    } else if (zoneId === 'security') {
      connectors.pulse('security', 'kernel', accent)
      connectors.pulse('security', 'comms', accent)
    } else if (zoneId === 'hive_ai') {
      connectors.pulse('hive_ai', 'creative', accent)
      connectors.pulse('hive_ai', 'browser', accent)
      connectors.pulse('file_system', 'hive_ai', accent)
    } else if (zoneId === 'notes') {
      connectors.pulse('notes', 'file_system', accent)
    } else if (zoneId === 'backup') {
      connectors.pulse('backup', 'file_system', accent)
    } else {
      connectors.pulse(zoneId, 'file_system', accent)
    }
    return true
  }

  function pickTarget(x, y, camera) {
    ray.setFromCamera({x, y}, camera)
    const oh = ray.intersectObjects(parts.children, false)[0]
    const occluderDist = oh ? oh.distance : Infinity
    const sh = ray.intersectObject(cyber.portalHit, false)[0]
    if (sh?.object.userData.sandbox) {
      return {kind: 'sandbox', id: 'base', label: 'Fun Realm · Sandbox'}
    }
    const gh = ray.intersectObjects(godHits, false)[0]
    if (gh?.object.userData.god && gh.distance < occluderDist) {
      return {kind: 'god', id: gh.object.userData.god, zoneId: gh.object.userData.zone}
    }
    const zh = ray.intersectObjects(zoneHitMeshes, false)[0]
    if (zh?.object.userData.zone && zh.distance < occluderDist) {
      return {kind: 'zone', id: zh.object.userData.zone}
    }
    return null
  }

  function clearHover() {
    cyber.setHovered(false)
    if (hoveredZoneId) {
      zoneControllers.get(hoveredZoneId)?.setHovered(false)
      hoveredZoneId = null
    }
  }

  function hover(x, y, camera) {
    const hit = pickTarget(x, y, camera)
    cyber.setHovered(hit?.kind === 'sandbox')
    const nextHover = hit && hit.kind !== 'sandbox' ? (hit.kind === 'zone' ? hit.id : hit.zoneId) : null
    if (nextHover !== hoveredZoneId) {
      if (hoveredZoneId) zoneControllers.get(hoveredZoneId)?.setHovered(false)
      hoveredZoneId = nextHover
      if (hoveredZoneId) zoneControllers.get(hoveredZoneId)?.setHovered(true)
    }
    return hit
  }

  return {
    scene, place, eye, gods, sandboxPortalPos: SANDBOX_PORTAL_POS,
    get theme() { return currentTheme },
    get activeZone() { return activeZoneId },
    get asciiMode() { return asciiMode },
    setAsciiMode(enabled) {
      asciiMode = Boolean(enabled)
      applyTreeSky()
      return {
        enabled: asciiMode,
        cellWidth: 6.0,
        cellHeight: 9.0,
        blackThreshold: 0.052,
        contrast: 1.32,
        colorQuantize: 14.0,
        shadowTint: currentTheme === 'steampunk' ? '#090604' : '#050610',
        fogColor: currentTheme === 'steampunk' ? '#24180f' : '#131032',
        atmosFog: 0.36,
        depthNear: 20.0,
        depthFar: 46.0,
      }
    },
    getAsciiSettings() {
      return {
        enabled: asciiMode,
        cellWidth: 6.0,
        cellHeight: 9.0,
        blackThreshold: 0.052,
        contrast: 1.32,
        colorQuantize: 14.0,
        shadowTint: currentTheme === 'steampunk' ? '#090604' : '#050610',
        fogColor: currentTheme === 'steampunk' ? '#24180f' : '#131032',
        atmosFog: 0.36,
        depthNear: 20.0,
        depthFar: 46.0,
      }
    },
    setTheme,
    focusZone,
    clearZoneFocus: () => setActiveZone(null),
    clearHover,
    cancelFlight() { flight = null },
    triggerZoneAction,
    setZoneScene(zoneId, sceneIndex) {
      return zoneControllers.get(zoneId)?.diorama?.setScene(sceneIndex) ?? null
    },
    getZoneState(zoneId) {
      const ctrl = zoneControllers.get(zoneId)
      const zone = ZONE_BY_ID[zoneId]
      if (!ctrl || !zone) return null
      const primary = interactions.get(zone.primaryGod)?.getSnapshot() ?? null
      return {
        id: zoneId,
        active: activeZoneId === zoneId,
        diorama: ctrl.diorama.getInfo(),
        entranceName: zone.entranceName ?? '',
        culture: zone.culture ?? '',
        interaction: primary,
      }
    },
    getInteractionSnapshot(godId) {
      return interactions.get(godId)?.getSnapshot() ?? null
    },
    handoff(from, to, colour, done) {
      if (from === to) from = 'genie' === to ? 'zeus' : 'genie'
      const zFrom = getZoneForGod(from), zTo = getZoneForGod(to)
      interactions.get(from)?.triggerHandoff(zTo?.id ?? null)
      interactions.get(to)?.triggerHandoff(zFrom?.id ?? null)
      if (zFrom && zTo) connectors.pulse(zFrom.id, zTo.id, colour)
      const a = SEATS[from].clone().setY(SEATS[from].y + 1.25)
      const b = SEATS[to].clone().setY(SEATS[to].y + 1.25)
      const mid = a.clone().add(b).multiplyScalar(0.5)
      mid.z += 2.2
      mid.y += 2.0
      const mesh = new THREE.Mesh(box, new THREE.MeshStandardMaterial({color: colour, emissive: colour, emissiveIntensity: 2.2}))
      scene.add(mesh)
      parcels.push({mesh, path: new THREE.QuadraticBezierCurve3(a, mid, b), t: 0, done})
      if (parcels.length > 12) { const p = parcels.shift(); p.mesh.material.dispose(); p.mesh.removeFromParent(); p.done?.() }
    },
    pickTarget,
    pick(x, y, camera) {
      const h = pickTarget(x, y, camera)
      return h?.kind === 'god' ? h.id : null
    },
    hover,
    head: (g, out) => out.copy(SEATS[g]).setY(SEATS[g].y + 1.95),
    look,
    whole,
    update(dt, camera, {working, frozen, busy, telemetry = null}) {
      uTime.value += frozen ? 0 : dt
      uCalm.value = frozen ? 0 : 1

      if (flight) {
        flight.t = Math.min(1, flight.t + dt / flight.dur)
        const s = flight.t * flight.t * (3 - 2 * flight.t)
        const turn = Math.atan2(Math.sin(flight.toYaw - flight.fromYaw), Math.cos(flight.toYaw - flight.fromYaw))
        now.yaw = flight.fromYaw + turn * s
        now.pitch = flight.fromPitch + (flight.toPitch - flight.fromPitch) * s
        now.far = flight.fromFar + (flight.toFar * Math.max(1, 0.85 / camera.aspect) - flight.fromFar) * s
        now.target.lerpVectors(flight.fromTarget, flight.toTarget, s)
        // Subtle theatrical arc boost mid-flight for spline feel.
        now.target.y += Math.sin(flight.t * Math.PI) * 0.45
        if (flight.t >= 1) flight = null
      } else {
        const turn = Math.atan2(Math.sin(eye.yaw - now.yaw), Math.cos(eye.yaw - now.yaw))
        const k = 1 - Math.exp(-dt * 4.5)
        now.yaw += turn * k
        now.pitch += (eye.pitch - now.pitch) * k
        now.far += (eye.far * Math.max(1, 0.85 / camera.aspect) - now.far) * k
        now.target.lerp(eye.target, k)
      }

      camera.position.set(
        Math.sin(now.yaw) * Math.cos(now.pitch),
        Math.sin(now.pitch),
        Math.cos(now.yaw) * Math.cos(now.pitch),
      ).multiplyScalar(now.far).add(now.target)
      camera.lookAt(now.target)

      // Rotating starry cosmos + cybernetic-steampunk chassis/portal animations
      cosmos.update(dt, frozen)
      cyber.update(dt, uTime.value, frozen)

      // Ambient glowing bugs drifting around the World Tree
      treeBugs.update(dt, frozen)
      cloth.update(dt, camera.position, {frozen, pxPerMetreAtOne: PRINT.uPrintPx.value * camera.projectionMatrix.elements[5]})

      // Ambient drifting airships in Steampunk sky
      if (!frozen && steampunkSky.visible) {
        airships.forEach((s, i) => {
          s.position.y += Math.sin(uTime.value * 0.7 + i * 2.1) * dt * 0.25
        })
      }

      const activeZones = new Set()
      if (working) {
        for (const g of working) {
          const z = getZoneForGod(g)
          if (z) activeZones.add(z.id)
        }
      }
      for (const ctrl of zoneControllers.values()) {
        ctrl.update(dt, uTime.value, {frozen, telemetry})
      }
      const g = telemetry?.gpu
      const telemetryLive = Boolean(g && (Number.isFinite(g.load_pct) || Number.isFinite(g.vram_used_gb) || Number.isFinite(g.temp_c)))
      connectors.update(dt, uTime.value, {frozen, telemetryLive, activeZones})

      let n = 0
      for (const g of GODS) {
        const z = getZoneForGod(g)
        const isFocused = Boolean(z && (z.id === activeZoneId || z.id === hoveredZoneId))
        const on = working.has(g)
        const snap = interactions.get(g)?.step(dt, {
          focused: isFocused,
          working: on,
          telemetryActive: z?.id === 'telemetry' && telemetryLive,
          frozen,
        })
        const a = gods.get(g)
        if (!a) continue
        const near = a.root.position.distanceTo(camera.position)
        a.wait = (a.wait ?? Math.random() * 0.1) + dt
        if (!frozen && a.wait > (near > 16 ? (on ? 0.05 : 0.14) : 0)) {
          a.pose(a.wait, 'sit', on || snap?.state === 'HANDOFF' ? 0.58 : snap?.state === 'USER_FOCUS' ? 0.25 : 0)
          a.wait = 0
        }
        if (!frozen) {
          const baseYaw = Math.atan2(SEATS[g].x * 0.25, 4.0)
          const focusYaw = Math.atan2(camera.position.x - SEATS[g].x, camera.position.z - SEATS[g].z)
          const yawDelta = Math.atan2(Math.sin(focusYaw - baseYaw), Math.cos(focusYaw - baseYaw))
          a.root.rotation.y = baseYaw + yawDelta * (snap?.focusWeight ?? 0) * 0.35
        }
        rings.get(g).material.color.set(colourOf(g)).multiplyScalar(on ? 1.85 + Math.sin(uTime.value * 5) * 0.7 : isFocused ? 1.55 : busy.has(g) ? 1.25 : 0.52)
      }
      for (let i = parcels.length - 1; i >= 0; i--) {
        const p = parcels[i]
        p.t += dt / 1.9
        if (p.t >= 1) { p.mesh.material.dispose(); p.mesh.removeFromParent(); parcels.splice(i, 1); p.done?.(); continue }
        const e = p.t * p.t * (3 - 2 * p.t)
        p.path.getPoint(e, p.mesh.position)
        p.mesh.rotation.set(p.t * 5, p.t * 7, 0)
        for (let j = 1; j < 12 && n < 160; j++) {
          p.path.getPoint(Math.max(0, e - j * 0.014), leafObj.position)
          leafObj.position.y += Math.sin(j * 9 + uTime.value * 9) * 0.05
          leafObj.rotation.set(j, 0, 0)
          leafObj.scale.setScalar(1.3 - j * 0.1)
          leafObj.updateMatrix()
          sparks.setMatrixAt(n++, leafObj.matrix)
        }
      }
      sparks.count = n
      sparks.instanceMatrix.needsUpdate = true
    },
    dispose() {
      place.envTarget?.dispose?.()
      place.envTarget = null
      for (const ctrl of zoneControllers.values()) ctrl.dispose()
      for (const a of gods.values()) a.dispose?.()
      gods.clear()
      for (const p of parcels) { p.mesh.material.dispose(); p.mesh.removeFromParent() }
      parcels.length = 0
      connectors.dispose()
      cosmos.dispose(); cyber.dispose()
      treeBugs.dispose(); cloth.dispose(); air.dispose()
      mats.dispose()
      bark.dispose()
      drawers.dispose()
      starGeo.dispose()
      stars.dispose()
      stars.material.dispose()
      blade.dispose()
      leaves.dispose()
      leaves.material.dispose()
      halo.dispose()
      box.dispose()
      sparks.dispose()
      sparks.geometry.dispose()
      sparks.material.dispose()
      for (const g of treeGeos) g.dispose()
      for (const m of treeMats) m.dispose()
    },
  }
}
