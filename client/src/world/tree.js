// Level 0, the World Tree: 5 vertical strata + central spine, 13 stylized dual-theme OS zones,
// 24 rigged Pantheon avatars, spiral staircase, diegetic data-flow conduits, and spline camera rig.
import {THREE, NOISE, detail, createPlace, setPlaceSky} from './stage.js'
import {GODS, PANTHEON_ROSTER, loadGod, colourOf} from './gods.js'
import {ZONES, ZONE_BY_ID, OVERVIEW_CAMERA, getZoneForGod, seatPositionForGod} from './zones.js'
import {THEMES, DEFAULT_THEME, normalizeTheme, applyPlaceLighting} from './themes.js'
import {createThemeMaterials, buildZoneDioramaPlatform} from './landmarks.js'
import {buildConnectors} from './connectors.js'
import {createGodInteractionController} from './god-interaction.js'
import {createAmbientBugs} from './sandbox/ambient-critters.js'
import {createClothSystem} from './sandbox/cloth.js'
import {PRINT} from './sandbox/printed-body.js'
import {tagAsciiMaterial} from '../../../scaffold/interface/genesis/arena/realm-ascii-shader.mjs'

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

function tintLeaves(leaves, theme, tips, rand) {
  const c = new THREE.Color()
  const count = leaves.count
  for (let i = 0; i < count; i++) {
    const t = tips[i % tips.length]
    const crownTint = t.y > 20 && rand() < 0.34
    const hue = crownTint ? theme.foliageGoldHue : theme.foliageHueBase + rand() * theme.foliageHueSpan
    c.setHSL(hue, theme.foliageSat, theme.foliageLight + rand() * 0.16)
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
    if (asciiMode) setPlaceSky(place, ASCII_TREE_SKIES[currentTheme] ?? ASCII_TREE_SKIES.arcane, 0.0036)
    else setPlaceSky(place, cfg.sky, cfg.fogDensity)
  }
  applyTreeSky()
  applyPlaceLighting(place, currentTheme)

  const mats = createThemeMaterials(THREE, currentTheme)
  const uSap = {value: new THREE.Color(themeCfg().barkSap)}
  const bark = detail(new THREE.MeshStandardMaterial({
    color: themeCfg().bark,
    roughness: themeCfg().barkRoughness,
  }), {
    uniforms: {uTime, uSap},
    fragment: `
float ridge=vnoise(vec2(atan(vAt.z,vAt.x)*9.,vAt.y*.55)+fbm(vAt.xy*1.3)*1.6),fine=vnoise(vAt.xy*7.+vAt.z*5.);
diffuseColor.rgb*=mix(.36,1.32,smoothstep(.2,.8,ridge))*(.76+.48*fine);
diffuseColor.rgb=mix(diffuseColor.rgb,vec3(.24,.38,.22),smoothstep(.58,.86,fbm(vAt.xz*.9+vAt.y*.4))*.45);
float vein=smoothstep(.04,.0,abs(ridge-.32))*smoothstep(.42,.7,fbm(vAt.xy*.6+3.));
totalEmissiveRadiance+=uSap*vein*(.5+.5*sin(vAt.y*1.4-uTime*1.5))*1.15;`,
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

  addLimb(limb(new THREE.CatmullRomCurve3([V(0, -1.4, -0.4), V(0.35, 3.8, -0.35), V(-0.35, 9.5, -0.65), V(0.25, 15.2, -0.45), V(0, 20.6, -0.2)]), 3.1, 1.35, 0.2, 64, lean ? 18 : 32))

  // Flared roots arching neatly over Backup (L), Kernel (C), and Terminal (R) caverns.
  const rootPaths = [
    [V(-1.4, 2.6, 0.2), V(-3.8, 0.5, 0.6), V(-6.4, -1.1, 1.0), V(-11.2, -4.4, 1.4)],
    [V(-0.8, 2.2, 0.4), V(-2.2, 0.2, 0.7), V(-3.6, -1.4, 0.8), V(-4.2, -4.4, 1.0)],
    [V(0.8, 2.2, 0.4), V(2.2, 0.2, 0.7), V(3.6, -1.4, 0.8), V(4.2, -4.4, 1.0)],
    [V(1.4, 2.6, 0.2), V(3.8, 0.5, 0.6), V(6.4, -1.1, 1.0), V(11.2, -4.4, 1.4)],
    [V(0, 1.8, -1.4), V(0.4, -0.8, -2.5), V(0, -2.8, -3.2), V(0, -5.2, -2.8)],
  ]
  for (const pts of rootPaths) addLimb(limb(new THREE.CatmullRomCurve3(pts), 1.05, 0.24, 0.22, 22, lean ? 7 : 10))

  // Main supporting boughs reaching every upper/mid platform and upper crown canopy.
  const tips = []
  for (const z of ZONES) {
    if (z.stratum < 1 || z.id === 'file_system' || z.id === 'hive_ai') continue
    const sx = z.pos[0] > 0 ? 1.4 : -1.4
    const from = V(sx, z.pos[1] - 2.3, -0.3)
    const mid = V(z.pos[0] * 0.48, z.pos[1] - 1.1, z.pos[2] * 0.55)
    const to = V(z.pos[0] * 0.92, z.pos[1] - 0.15, z.pos[2] - 0.2)
    addLimb(limb(new THREE.CatmullRomCurve3([from, mid, to]), 0.85, 0.24, 0.18, 20, lean ? 7 : 9))
    tips.push(V(z.pos[0] * 1.12, z.pos[1] + 2.8, z.pos[2] - 1.6))
  }
  for (let i = 0; i < 8; i++) {
    const a = Math.PI * 0.55 + (i / 7) * Math.PI * 0.9 // arc strictly behind and flanking the Crown dais
    const r = 6.2 + (i % 2) * 2.1
    const end = V(Math.sin(a) * r, 24.6 + (i % 3) * 0.8, Math.cos(a) * r * 0.65 - 2.6)
    addLimb(limb(new THREE.CatmullRomCurve3([V(0, 20.0, -1.0), V(Math.sin(a) * r * 0.45, 22.6, Math.cos(a) * r * 0.35 - 1.8), end]), 0.72, 0.15, 0.16, 18, 8))
    tips.push(end)
  }
  for (let i = 0; i < 20; i++) {
    const a = Math.PI * 0.48 + (i / 19) * Math.PI * 1.04
    const r = 3.2 + (i % 4) * 1.65
    tips.push(V(Math.sin(a) * r, 26.2 + Math.cos(i * 1.7) * 1.1 - r * 0.08, Math.cos(a) * r * 0.55 - 3.2))
  }

  // Instanced canopy foliage, re-tinted instantly on theme swap.
  const blade = new THREE.PlaneGeometry(0.46, 0.72, 1, 2)
  {
    const p = blade.attributes.position
    for (let i = 0; i < p.count; i++) {
      p.setXYZ(i, p.getX(i) * (Math.abs(p.getY(i)) < 0.12 ? 1 : 0.28), p.getY(i), Math.abs(p.getY(i)) < 0.12 ? 0.08 : 0)
    }
    blade.computeVertexNormals()
  }
  const N = lean ? 2200 : 7200
  const leaves = new THREE.InstancedMesh(blade, tagAsciiMaterial(detail(new THREE.MeshStandardMaterial({side: THREE.DoubleSide, roughness: 0.72}), {
    uniforms: {uTime, uCalm},
    vertex: `float w=sin(uTime*1.3+vAt.x*.8+vAt.y*1.1)*.055*uCalm;transformed.x+=w;`,
    fragment: `float mid=smoothstep(.02,.0,abs(vIn.x));diffuseColor.rgb*=.72+.52*vnoise(vAt.xy*3.)-mid*.18;totalEmissiveRadiance+=diffuseColor.rgb*.15;`,
  }), 'foliage'), N)
  const leafObj = new THREE.Object3D()
  const makeRng = seed => { let s = seed; return () => (s = s * 16807 % 2147483647) / 2147483647 }
  const rng = makeRng(17)
  for (let i = 0; i < N; i++) {
    const t = tips[i % tips.length]
    const r = (t.y > 21 ? 2.4 : 1.3) * Math.cbrt(rng())
    const a = rng() * 6.283, b = Math.acos(2 * rng() - 1)
    leafObj.position.set(t.x + Math.sin(b) * Math.sin(a) * r, t.y + Math.cos(b) * r * 0.58, t.z + Math.sin(b) * Math.cos(a) * r)
    leafObj.rotation.set(rng() * 6, rng() * 6, rng() * 6)
    leafObj.scale.setScalar(0.7 + rng() * 0.85)
    leafObj.updateMatrix()
    leaves.setMatrixAt(i, leafObj.matrix)
  }
  tintLeaves(leaves, themeCfg(), tips, makeRng(91))
  leaves.castShadow = !lean
  leaves.frustumCulled = false
  scene.add(leaves)

  // Ground shore cutaway (strictly behind z = 0.0 so subterranean roots Backup/Kernel/Terminal stay open in front!)
  const groundBank = new THREE.Mesh(trackGeo(new THREE.BoxGeometry(30, 0.85, 8.2)), mats.stone)
  groundBank.position.set(0, -0.45, -4.4)
  groundBank.receiveShadow = !lean
  scene.add(groundBank)

  const earthTrim = new THREE.Mesh(trackGeo(new THREE.BoxGeometry(30.4, 0.34, 0.65)), mats.wood)
  earthTrim.position.set(0, -0.05, -0.25)
  scene.add(earthTrim)

  // Reflecting Moon-Mirror Water Shader for World Tree river & coastal apron pools (matId = 1 Water ASCII glyphs!)
  const treeWaterMat = trackMat(new THREE.ShaderMaterial({
    transparent: false, side: THREE.DoubleSide,
    uniforms: {uTime, uLow: place.skyUniforms.low, uHigh: place.skyUniforms.high, uGlow: place.skyUniforms.glow},
    vertexShader: 'varying vec3 w;void main(){vec4 a=modelMatrix*vec4(position,1.);w=a.xyz;gl_Position=projectionMatrix*viewMatrix*a;}',
    fragmentShader: NOISE + `varying vec3 w;uniform float uTime;uniform vec3 uLow,uHigh,uGlow;
void main(){vec2 p=w.xz*.48;float w1=fbm(p+vec2(uTime*.12,-uTime*.08)),w2=fbm(p*2.1-vec2(uTime*.14,uTime*.1));
 float e=.12;float b=fbm(p+vec2(e,0.)+vec2(uTime*.12,-uTime*.08)),c=fbm(p+vec2(0.,e)+vec2(uTime*.12,-uTime*.08));
 float ring=sin(length(w.xz)*2.6-uTime*3.2)*exp(-length(w.xz)*.07)*.42;
 vec3 n=normalize(vec3((w1-b)*2.+ring*.3,1.,(w1-c)*2.+ring*.3));vec3 v=normalize(cameraPosition-w);
 float fres=pow(1.-max(dot(n,v),0.),2.4);vec3 r=reflect(-v,n);
 vec3 col=mix(vec3(.02,.04,.1),mix(uLow*1.1,uHigh,smoothstep(0.,.6,max(r.y,0.))),.3+.68*fres);
 vec3 moonDir=normalize(vec3(-.14,.30,-.94));float ms=pow(max(dot(r,moonDir),0.),24.)*1.85;
 col+=mix(vec3(.82,.94,1.),uGlow,.5)*ms*(.55+.45*sin(w.z*6.+uTime*2.6+w1*5.));
 col+=uGlow*smoothstep(.22,.5,abs(ring))*.65;
 gl_FragColor=vec4(col,0.88);}`,
  }))
  const waterPlane = new THREE.Mesh(trackGeo(new THREE.PlaneGeometry(34, 14).rotateX(-Math.PI / 2)), treeWaterMat)
  waterPlane.position.set(0, 0.08, -7.2)
  scene.add(waterPlane)

  // Left & right coastal/river apron pools flanking the cutaway without covering the root vaults
  for (const sx of [-1, 1]) {
    const pool = new THREE.Mesh(trackGeo(new THREE.CircleGeometry(4.6, 24).rotateX(-Math.PI / 2)), treeWaterMat)
    pool.position.set(sx * 10.6, 0.1, 1.4)
    scene.add(pool)
  }

  // Ambient glowing winged bugs drifting around the World Tree canopy & reflecting pools
  const treeBugs = createAmbientBugs({
    THREE, scene, count: 52, lean,
    zones: [
      {cx: 0, cz: 0, rx: 14, rz: 10, yMin: 1.0, yMax: 23.0},
      {cx: 0, cz: -6, rx: 14, rz: 5, yMin: 0.4, yMax: 3.5},
    ],
    ground: () => 0,
    primary: '#7ff5e0', accent: '#ffd580',
  })

  const earthBacking = new THREE.Mesh(trackGeo(new THREE.BoxGeometry(28.5, 5.2, 3.6)), mats.stone)
  earthBacking.position.set(0, -3.0, -3.2)
  earthBacking.receiveShadow = !lean
  scene.add(earthBacking)

  const rootFloor = new THREE.Mesh(trackGeo(new THREE.BoxGeometry(29.5, 0.55, 7.6)), mats.stone)
  rootFloor.position.set(0, -4.25, -0.2)
  rootFloor.receiveShadow = !lean
  scene.add(rootFloor)

  // Arched subterranean root-canopy vault ceiling framing Backup, Kernel, and Terminal caverns
  for (const vx of [-8.8, 0, 8.8]) {
    const vaultArch = new THREE.Mesh(trackGeo(new THREE.TorusGeometry(3.55, 0.28, 6, lean ? 12 : 18, Math.PI)), bark)
    vaultArch.position.set(vx, -3.2, -0.15)
    scene.add(vaultArch)
  }

  // Front-facing cutaway trunk core (File System): dark recess, instanced drawer banks & warm half-flight lanterns
  // Leave y = 9.0..12.2 open for Poseidon's hollowed trunk platform & CharacterDiorama alcove.
  const recess = new THREE.Mesh(trackGeo(new THREE.BoxGeometry(2.35, 16.5, 0.45)), mats.iron)
  recess.position.set(0, 10.1, 1.05)
  scene.add(recess)
  const drawerGeo = trackGeo(new THREE.BoxGeometry(0.46, 0.34, 0.14))
  const drawerPos = []
  for (let r = 0; r < 13; r++) {
    const y = 2.4 + r * 1.28
    if (y > 8.8 && y < 12.4) continue
    for (let c = 0; c < 3; c++) drawerPos.push([(c - 1) * 0.62, y, 1.28])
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
  for (const ly of [4.2, 8.2, 13.4, 17.4]) {
    const lantern = new THREE.Mesh(trackGeo(new THREE.SphereGeometry(0.16, 8, 6)), mats.glowWarm)
    lantern.position.set(ly % 8.4 < 4.2 ? -0.92 : 0.92, ly, 1.56)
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
    bark.color.set(cfg.bark)
    bark.roughness = cfg.barkRoughness
    uSap.value.set(cfg.barkSap)
    crownLight.color.set(cfg.accentLights.crown.color)
    crownLight.intensity = cfg.accentLights.crown.intensity
    spineLight.color.set(cfg.accentLights.spine.color)
    spineLight.intensity = cfg.accentLights.spine.intensity
    coreLight.color.set(cfg.accentLights.core.color)
    coreLight.intensity = cfg.accentLights.core.intensity
    mats.applyTheme(clean)
    tintLeaves(leaves, cfg, tips, makeRng(91))
    arcaneSky.visible = clean === 'arcane'
    steampunkSky.visible = clean === 'steampunk'
    for (const ctrl of zoneControllers.values()) ctrl.setTheme(clean)
    connectors.setTheme(clean)
    return clean
  }

  function triggerZoneAction(zoneId, action) {
    const b = banners.get(zoneId); if (b) cloth.impulse({x: b.centre.x, y: b.centre.y, z: b.centre.z - .8}, 2.5, 7)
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
    if (hoveredZoneId) {
      zoneControllers.get(hoveredZoneId)?.setHovered(false)
      hoveredZoneId = null
    }
  }

  function hover(x, y, camera) {
    const hit = pickTarget(x, y, camera)
    const nextHover = hit ? (hit.kind === 'zone' ? hit.id : hit.zoneId) : null
    if (nextHover !== hoveredZoneId) {
      if (hoveredZoneId) zoneControllers.get(hoveredZoneId)?.setHovered(false)
      hoveredZoneId = nextHover
      if (hoveredZoneId) zoneControllers.get(hoveredZoneId)?.setHovered(true)
    }
    return hit
  }

  return {
    scene, place, eye, gods,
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
      treeBugs.dispose(); cloth.dispose()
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
