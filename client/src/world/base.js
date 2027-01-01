// The unified living world: Minecraft-style voxel homestead (blocks, furniture, portals, vault, workers)
// merged seamlessly with the destructible Arena City, Townie Meadow, and full Spell Engine (Cleave, Blue, Purple, Domain & 24-god spells).
import {THREE, detail, createPlace, setPlaceSky, setPlaceTimeOfDay, label} from './stage.js'
import {GLTFLoader} from 'spatial-loader'
import {meshOf} from '../../../scaffold/interface/genesis/arena/yard.mjs'
import {catalogItem} from '../../../scaffold/interface/genesis/arena/forge/catalog.mjs'
import {createWorld} from '../../../scaffold/interface/genesis/arena/world.mjs'
import {createSpellFX, SPELLS} from '../../../scaffold/interface/genesis/arena/spell-fx.mjs'
import {createRig, samplePose} from '../../../scaffold/interface/genesis/arena/brawler.mjs'
import {createBlocks} from './blocks3d.js'
import {createCrew} from './crew.js'
import {CRATES, DESK, templeSite} from './plans.js'
import {FLOOR, look} from './room.js'
import {colourOf, bytesOf} from './gods.js'
import {createMyr5Material} from './sandbox/myr5-shading.js'
import {createCityCitizens} from './sandbox/city-citizens.js'
import {createPlayerBody} from './sandbox/player-body.js'
import {createGtaMonsters, createMonsterShadedMaterial, heatForSpell, formatWantedStars} from './sandbox/gta-monsters.js'
import {createFirstPersonViewmodel} from './sandbox/fp-viewmodel.js'
import {createDistantPixelCritters, createAmbientBugs} from './sandbox/ambient-critters.js'
import {createBiomeLayer} from './sandbox/skyscraper-toppers.js'
import {createCityNeonDressing} from './sandbox/city-neon.js'
import {createBillboards} from './sandbox/billboards.js'
import {createCoaches} from './sandbox/coaches.js'
import {createClothSystem} from './sandbox/cloth.js'
import {createPrintedAir, LAMPS, waterBed} from './sandbox/printed-air.js'
import {BIOME_ORDER, getBiomeSpec} from './sandbox/biome-specs.js'
export {BIOME_ORDER, getBiomeSpec, heatForSpell, formatWantedStars}

const V = (x = 0, y = 0, z = 0) => new THREE.Vector3(x, y, z)
export const STARS = 5                                          // blows he can take

// Maps Arena local (ax, ay, az) -> Base world (ax + 22, ay + 4, az - 20).
// Voxel 64x64 homestead [0..64, 0..64] sits cleanly in Arena local [-22..+42, +20..+84]:
// zero overlap with City Plaza buildings (ax <= -24.2), Standing Stones (az <= 7.5), Windmill, Watchtower, or Pond (ax >= 48).
export const BASE_ARENA_OFFSET = Object.freeze({x: 22, y: FLOOR, z: -20})
export const BASE_ARENA_CUTOUT = Object.freeze({x0: -22, x1: 42, z0: 20, z1: 84})
export const BASE_WORLD_BOUNDS = Object.freeze({minX: -90, maxX: 132, minZ: -130, maxZ: 90})
// Keep the nearest few in stable insertion order. The air shader measures
// distance on the ground, while the point lights use all three coordinates.
export function createNearestLights(limit, spatial = false) {
  const pool = Array.from({length: limit}, () => ({x: 0, y: 0, z: 0, power: 0, colour: null, distance: 0}))
  const items = []
  let eye
  function reset(from) {
    eye = from
    items.length = 0
  }
  function add(x, y, z, power, colour) {
    const dx = x - eye.x, dy = spatial ? y - eye.y : 0, dz = z - eye.z
    const distance = dx * dx + dy * dy + dz * dz
    const count = items.length
    if (count === limit && distance >= items[count - 1].distance) return
    let i = count === limit ? count - 1 : count
    const slot = count === limit ? items[i] : pool[i]
    while (i > 0 && items[i - 1].distance > distance) {
      items[i] = items[i - 1]
      i--
    }
    slot.x = x
    slot.y = y
    slot.z = z
    slot.power = power
    slot.colour = colour
    slot.distance = distance
    items[i] = slot
  }
  return {reset, add, items}
}

export const BASE_WORLD_SPOTS = Object.freeze({
  homestead: {name: 'Homestead', x: 32, y: FLOOR, z: 45, yaw: 0, pitch: -0.05},
  city: {name: 'Troll City', x: -40, y: FLOOR, z: -11, yaw: 0.42, pitch: -0.04},
  meadow: {name: 'Townie Meadow', x: 46, y: FLOOR, z: -14, yaw: -0.55, pitch: -0.04},
})
/** Not in the row below: it does not go off somewhere, it changes how he moves (sandbox/sky-fight.js). 9 lifts off, 0 sets him down. */
export const SKY_SPELL = Object.freeze({id: 'genie.sky_fist', name: 'Sky Fist', key: '9', colour: '#ffb347'})
export const BASE_SPELL_LOADOUT = Object.freeze([
  {id: 'genie.cleave', name: 'Troll Cleave', key: '1', colour: SPELLS['genie.cleave'][0]},
  {id: 'genie.blue', name: 'Blue', key: '2', colour: SPELLS['genie.blue'][0]},
  {id: 'genie.purple', name: 'Purple', key: '3', colour: SPELLS['genie.purple'][0]},
  {id: 'genie.domain', name: 'Domain', key: '4', colour: SPELLS['genie.domain'][0]},
  {id: 'zeus.keraunos_chain', name: 'Keraunos', key: '5', colour: SPELLS['zeus.keraunos_chain'][0]},
  {id: 'pele.caldera_forge', name: 'Caldera', key: '6', colour: SPELLS['pele.caldera_forge'][0]},
  {id: 'poseidon.tidal_surge', name: 'Tidal', key: '7', colour: SPELLS['poseidon.tidal_surge'][0]},
  {id: 'ganesh.obstacle_breaker', name: 'Breaker', key: '8', colour: SPELLS['ganesh.obstacle_breaker'][0]},
])

export function createBase({lean, room, onState, stage = null, onSpellHit = null, onShake = null, onSay = null, onWantedChange = null, onPlayerHit = null, onMonsterDefeated = null}) {
  const place = createPlace('base', lean, stage?.shared), {scene} = place, blocks = createBlocks({room, lean}), crew = createCrew({scene, room, lean, onState}), cast = o => { o.traverse(m => { if (m.isMesh) m.castShadow = m.receiveShadow = !lean }); return o }
  place.sun.target.position.set(32, 4, 34); place.sun.position.add(place.sun.target.position)
  scene.add(blocks.group)

  // ---- Merged Destructible City + Townie Meadow + Full Spell Engine
  const offsetVec = V(BASE_ARENA_OFFSET.x, BASE_ARENA_OFFSET.y, BASE_ARENA_OFFSET.z)
  const arenaShared = stage?.shared ?? {uTime: place.time, uDomain: {value: 0}, uDomainColor: {value: new THREE.Color('#9f7bff')}}
  const arenaWorld = createWorld({lean, shared: arenaShared, embed: true, baseCutout: BASE_ARENA_CUTOUT})
  for (const mesh of arenaWorld.place.children) {
    if (mesh.userData.arenaBlades) mesh.userData.pixelWind = true
  }
  arenaWorld.group.position.copy(offsetVec)
  arenaWorld.dawn(0)
  scene.add(arenaWorld.group)

  const arenaClock = {time: 0}
  const arenaCamera = stage?.camera ? stage.camera.clone() : new THREE.PerspectiveCamera(72, 16 / 9, 0.1, 700)
  let spellFX = null
  if (!stage?.is2D && stage?.post?.size) {
    const arenaStageShim = {
      scene: arenaWorld.group,
      world: arenaWorld,
      shared: arenaShared,
      post: stage.post,

      clock: arenaClock,
      camera: arenaCamera,
      lean,
    }
    spellFX = createSpellFX({
      stage: arenaStageShim,
      hooks: {
        hit(h) {
          const worldAt = h.at.clone().add(offsetVec)
          const blastR = Math.max(4.5, (h.r || 4.5) * 1.15)
          const blastForce = Math.max(10, (h.force || 12) * 0.95)
          cloth.impulse(worldAt, blastR * 1.8, blastForce)
          air.stir(worldAt.x, worldAt.z, blastForce / 6)
          const citRes = citizens.blast(worldAt, blastR, blastForce)
          const coachRes = coaches.blast(worldAt, blastR, blastForce)
          const mobRes = gtaMonsters.blast(worldAt, blastR + 1.5, blastForce, Math.max(4, Math.round((h.force || 12) * 0.35)))
          if (citRes.heatDelta + coachRes.heatDelta > 0) gtaMonsters.addHeat(citRes.heatDelta + coachRes.heatDelta, 'spell_chaos', stage?.camera?.position ?? worldAt)
          onSpellHit?.({...h, at: worldAt, localAt: h.at, citizenHits: citRes.hits, monsterHits: mobRes.hits})
        },
        shake: k => onShake?.(k),
        targets: () => [],
        slow: () => {},
        echo: () => null,
        morph: () => {},
        still: () => {},
        sculpt: () => {},
        mend: () => {},
        brace: () => onSay?.('Bedrock holds.'),
        jump: () => {},
      },
    })
  }
  const worldGround = (wx, wz) => arenaWorld.ground(wx - BASE_ARENA_OFFSET.x, wz - BASE_ARENA_OFFSET.z) + BASE_ARENA_OFFSET.y
  const localFocus = V(), localFrom = V(), localAt = V()

  // ---- sparks for blows, breaking and finishing (declared early so citizens & monsters can burst on impact)
  const o3 = new THREE.Object3D()
  const burst = (at, colour, n = 24, force = 3) => spellFX?.burst(at.clone().sub(offsetVec), n, colour, {force: force * 2, size: .2, life: .8})

  // ---- Sandbox: Alien Biomes + Skyscraper Toppers, Physical HexGenieOS City Neon & Streetlamps, Sculpted Citizens & Escalating Monsters
  const biomeLayer = createBiomeLayer({THREE, parentGroup: arenaWorld.group, arenaWorld, lean})
  const cityNeon = createCityNeonDressing({THREE, parentGroup: arenaWorld.group, arenaWorld, lean})
  const billboards = createBillboards({THREE, parentGroup: arenaWorld.group, arenaWorld, bytesOf, lean})
  // ---- Cloth: capes on some citizens, banners on towers and lamp posts; everybody who walks into it moves it
  const cloth = createClothSystem({THREE, scene, ground: worldGround, lean})
  // ---- Water, mist and clouds: loose symbols; lamps lie mirrored in the water and light the mist
  for (const w of arenaWorld.waters) {
    w.material = waterBed({THREE, time:place.time, sky: place.skyUniforms, keepUniforms: w.material.uniforms})
    w.userData.pixelWater = true
  }
  const air = createPrintedAir({THREE, scene, time: place.time, sky: place.skyUniforms, lean, mist: {},
    pools: arenaWorld.waters.map(w => ({x: w.position.x + offsetVec.x, y: w.position.y + offsetVec.y, z: w.position.z + offsetVec.z, r: w.geometry.parameters.radius}))})
  const lampsNear = createNearestLights(LAMPS), wet = []
  let steps = 0
  const CAPES = ['#8a1a26', null, '#2a4a7c', '#7a1a24', null, '#4c3270', '#235a50', null, '#86602a']
  for (const b of cityNeon.bannerSpots) cloth.addBanner({...b, x: b.x + offsetVec.x, y: b.y + offsetVec.y, z: b.z + offsetVec.z})
  const citizens = createCityCitizens({
    onReady: (agent, i) => { const colour = CAPES[i % CAPES.length]; if (colour) agent.cape = cloth.addCape(agent.root, {colour}) },
    onGone: agent => { agent.cape?.dispose(); agent.cape = null },
    THREE, GLTFLoader, bytesOf, createRig, samplePose,
    scene, ground: worldGround, burst, lean,
    onCitizenStrikePlayer: c => onPlayerHit?.({kind: 'citizen', name: c.spec.name, damage: 1}),
  })
  const himself = createPlayerBody({THREE, GLTFLoader, bytesOf, createRig, samplePose, scene, cloth, lean})
  const coaches = createCoaches({THREE, GLTFLoader, bytesOf, makeMaterial: createMonsterShadedMaterial, scene, ground: worldGround, burst, lean})
  const gtaMonsters = createGtaMonsters({
    THREE, GLTFLoader, bytesOf,
    scene, ground: worldGround, burst, lean,
    onWantedChange,
    onMonsterStrikePlayer: m => onPlayerHit?.({kind: 'monster', name: m.arch.name, damage: m.arch.damage}),
    onMonsterDefeated,
  })

  // ---- Skyrim-style Dual First-Person Viewmodel Hands + Doctor Strange Time-Stone Rings (depth-cleared overlay)
  const viewmodel = createFirstPersonViewmodel({THREE, lean, fov: 60, aspect: stage?.camera?.aspect || 16 / 9})
  if (GLTFLoader && typeof document !== 'undefined') Promise.resolve().then(() => new GLTFLoader().parseAsync(bytesOf('player-hands'), '')).then(g => viewmodel.wear(g), () => {})   // without the pack he keeps the built hands
  const punchAnim = {combo: 0, lastAt: 0}
  let prevYaw = 0, prevPitch = 0

  // ---- Distant Pixelated Wildlife Critters (copied from Coach game) + Ambient Winged Bugs + Subtle Player Fill Light
  const critters = createDistantPixelCritters({THREE, scene, ground: worldGround, lean, seed: 2026})
  const bugs = createAmbientBugs({THREE, scene, ground: worldGround, lean, count: 84, primary: '#00f5ff', accent: '#ff3ce6'})
  const playerLantern = new THREE.PointLight('#fff0d8', 22, 22, 1.45)
  scene.add(playerLantern)

  // Time-of-day Sun (day: 06:00-18:30) vs Moon (night: 18:30-06:00) driven by local clock or manual toggle
  const initialHour = new Date().getHours() + new Date().getMinutes() / 60
  let isNightMode = initialHour < 6 || initialHour >= 18.5
  function setTimeOfDay(mode = 'auto') {
    if (mode === 'day' || mode === 'sun') isNightMode = false
    else if (mode === 'night' || mode === 'moon') isNightMode = true
    else {
      const h = new Date().getHours() + new Date().getMinutes() / 60
      isNightMode = h < 6 || h >= 18.5
    }
    setPlaceTimeOfDay(place, isNightMode)
    arenaWorld.setTimeOfDay?.(isNightMode)
    cityNeon.setTimeOfDay(isNightMode)
    billboards.setTimeOfDay(isNightMode)
    return {isNight: isNightMode, label: isNightMode ? 'Moon' : 'Sun'}
  }
  setTimeOfDay('auto')

  let currentBiomeId = 'classic'
  function populate(spec) { citizens.setBiome(spec.id); coaches.setBiome(spec); gtaMonsters.setBiome(spec.id); billboards.setBiome(spec.id) }
  populate(getBiomeSpec(currentBiomeId))
  function setBiome(biomeId) {
    const spec = getBiomeSpec(biomeId)
    if (spec.id !== currentBiomeId) populate(spec)
    currentBiomeId = spec.id
    const res = biomeLayer.applyBiome(spec.id)
    setPlaceSky(place, [spec.sky.zenith, spec.sky.high, spec.sky.low, spec.sky.glow], spec.sky.fogDensity)
    place.sun.color.set(spec.sky.sun)
    place.fill.color.set(spec.sky.ambient)
    place.fill.groundColor.set(spec.sky.soil)
    setPlaceTimeOfDay(place, isNightMode)
    arenaWorld.setTimeOfDay?.(isNightMode)
    cityNeon.setTimeOfDay(isNightMode)
    playerLantern.color.set(spec.sky.sun)
    air.weather(spec.mist ?? {colour: spec.sky.low, lit: spec.sky.ambient})
    critters.setBiomeTint(spec.sky.sun)
    bugs.setPalette(spec.wilderness.accent, spec.city.glow)
    return {...res, spec}
  }
  const lights = Array.from({length: lean ? 1 : 3}, () => { const l = new THREE.PointLight('#ffc27a', 34, 13, 1.7); scene.add(l); return l })
  const pointLights = createNearestLights(lights.length, true)
  const metal = new THREE.MeshStandardMaterial({color: '#4a4068', roughness: .45, metalness: .7}), gold = new THREE.MeshStandardMaterial({color: '#e0a93f', roughness: .3, metalness: .85, emissive: '#5a3a08'}), wood = detail(new THREE.MeshStandardMaterial({color: '#a87848', roughness: .85}), {fragment: 'float bd=fract(vIn.y*3.+.5);diffuseColor.rgb*=mix(.4,1.,smoothstep(0.,.1,min(bd,1.-bd)))*(.75+.4*vnoise(vec2(vAt.x*3.+vAt.z*3.,vAt.y*14.)));'})
  metal.userData.surface = 'Brushed Steel'
  gold.userData.surface = 'Gold Filigree'
  gold.userData.detailMask = .65
  wood.userData.surface = 'Shipping Crate'
  wood.userData.detailMask = .45
  const box = new THREE.BoxGeometry(1, 1, 1), stick = (g, m, x, y, z, a, b, c) => { const o = new THREE.Mesh(box, m); o.position.set(x, y, z); o.scale.set(a, b, c); g.add(o); return o }

  // ---- the vault: twenty crates, as many whole ones as the disk is full
  const vault = new THREE.Group(), crates = []; scene.add(vault); vault.position.set(CRATES.x, FLOOR, CRATES.z)
  for (let i = 0; i < 20; i++) { const c = stick(vault, wood, (i % 5 - 2) * .95, Math.floor(i / 10) * .92 + .45, -1.9 - Math.floor(i % 10 / 5) * .95, .86, .86, .86); const l = new THREE.LineSegments(new THREE.EdgesGeometry(box), new THREE.LineBasicMaterial({color: '#8f7bd0'})); l.position.copy(c.position); l.scale.copy(c.scale); vault.add(l); crates.push([c, l]) }
  cast(vault)
  // ---- where HIVE's own tasks are worked at
  const desk = new THREE.Group(); desk.position.set(DESK.x, FLOOR, DESK.z); stick(desk, metal, 0, .45, 0, 1.5, .9, 1); const gem = new THREE.Mesh(new THREE.OctahedronGeometry(.42), new THREE.MeshStandardMaterial({color: '#6ff0da', emissive: '#6ff0da', emissiveIntensity: 1.6, roughness: .2})); gem.position.y = 1.7; gem.userData.preserveTexture = true; desk.add(gem); cast(desk); scene.add(desk)

  // ---- portals
  const portals = new Map(), sheet = new THREE.PlaneGeometry(1.9, 2.9)
  function portal(god) {
    const {x, z, facing} = templeSite(god), m = new THREE.Mesh(sheet, new THREE.ShaderMaterial({side: THREE.DoubleSide, uniforms: {c: {value: new THREE.Color(colourOf(god))}, t: place.time}, vertexShader: 'varying vec2 u;void main(){u=uv;gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}',
      fragmentShader: 'varying vec2 u;uniform vec3 c;uniform float t;void main(){vec2 p=(u-.5)*vec2(1.,1.5);float r=length(p),a=atan(p.y,p.x);float s=sin(a*3.+r*22.-t*3.)*.5+.5;gl_FragColor=vec4(mix(c*.25,c*2.2,pow(s,3.)*smoothstep(.75,.05,r))+c*smoothstep(.1,.0,r),1.);}'}))
    m.position.set(x + .5, FLOOR + 1.45, z + .5); m.rotation.y = Math.atan2(facing[0], facing[1]); m.userData.portal = god; m.userData.preserveTexture = true; scene.add(m)
    portals.set(god, m)
  }
  // ---- basement cellar hatches: mounted inside starter homestead, built wings, and crafted houses (never carves x=24 wall)
  const basementEntrances = new Map()
  const hatchFrameMat = new THREE.MeshStandardMaterial({color: '#463222', roughness: 0.82})
  const hatchDoorMat = new THREE.MeshStandardMaterial({color: '#6b4d32', roughness: 0.72, emissive: '#1e1308', emissiveIntensity: 0.35})
  const hatchGlowMat = new THREE.MeshBasicMaterial({color: '#68ff9e'})
  function buildBasementHatch(id, labelText, x, y, z, yaw = 0) {
    if (basementEntrances.has(id)) return basementEntrances.get(id)
    const g = new THREE.Group()
    g.position.set(x, y, z)
    g.rotation.y = yaw
    g.userData.basementHatch = id
    g.userData.basementLabel = labelText
    const frame = stick(g, hatchFrameMat, 0, 0.08, 0, 1.56, 0.16, 1.56)
    const door = stick(g, hatchDoorMat, 0, 0.17, 0, 1.24, 0.08, 1.24)
    const ring = new THREE.Mesh(new THREE.TorusGeometry(0.14, 0.028, 8, 20), gold)
    ring.rotation.x = Math.PI / 2
    ring.position.set(0, 0.24, 0.28)
    const strip = stick(g, hatchGlowMat, 0, 0.22, -0.58, 0.9, 0.03, 0.06)
    g.add(ring)
    if (typeof document !== 'undefined') {
      const signTex = label(labelText, {w: 384, h: 96, size: 34, colour: '#eafff3', back: '#142621', middle: true})
      const sign = new THREE.Mesh(new THREE.PlaneGeometry(1.18, 0.3), new THREE.MeshBasicMaterial({map: signTex, side: THREE.DoubleSide}))
      sign.position.set(0, 0.95, -0.62)
      sign.userData.own = true
      g.add(sign)
    }
    g.traverse(o => { o.userData.basementHatch = id; o.userData.basementLabel = labelText })
    cast(g)
    scene.add(g)
    basementEntrances.set(id, {id, label: labelText, x, y, z, group: g, frame, door, strip})
    return basementEntrances.get(id)
  }
  function removeBasementHatch(id) {
    const entry = basementEntrances.get(id)
    if (!entry) return
    entry.group.traverse(o => {
      if (o.isMesh && !shared.has(o.geometry)) o.geometry.dispose()
      if (o.userData.own) { o.material.map?.dispose(); o.material.dispose() }
    })
    entry.group.removeFromParent()
    basementEntrances.delete(id)
  }
  // Starter voxel homestead hatch (interior clear spot, zero overlap with x=24 wall, doorway, or trophy shelf)
  buildBasementHatch('starter-home', 'HAUNT BASEMENT', 27.5, FLOOR, 25.0, 0)
  const WING_HATCHES = Object.freeze([
    ['wing-0', 'EAST WING CELLAR', 44.5, FLOOR, 25.5, 0],
    ['wing-1', 'WEST WING CELLAR', 17.5, FLOOR, 25.5, 0],
    ['wing-2', 'NORTH WING CELLAR', 31.5, FLOOR, 15.5, 0],
  ])
  function syncWingHatches() {
    for (const [id, title, hx, hy, hz, yaw] of WING_HATCHES) {
      const built = room.lists.trophies.some(t => (typeof t === 'string' ? t : t?.id) === id)
      if (built) buildBasementHatch(id, title, hx, hy, hz, yaw)
      else removeBasementHatch(id)
    }
  }
  syncWingHatches()

  function houseHatchPose(t) {
    const spec = catalogItem(t.item)
    if (!spec || spec.category !== 'HOUSE_STRUCTURE' || (t.item !== 'cottage' && t.item !== 'tower')) return null
    const cosY = Math.cos(t.yaw || 0), sinY = Math.sin(t.yaw || 0)
    // Place hatch outside the house push radius (foot + 1.1m) on local +Z (front door side)
    const oz = spec.foot + 1.1
    return {
      spec,
      x: t.x + oz * sinY,
      y: t.y,
      z: t.z + oz * cosY,
      yaw: t.yaw || 0,
    }
  }
  function syncHouseHatch(t) {
    const pose = houseHatchPose(t)
    if (!pose) return
    const id = 'house-' + t.id
    const existing = basementEntrances.get(id)
    if (existing) {
      existing.x = pose.x; existing.y = pose.y; existing.z = pose.z
      existing.group.position.set(pose.x, pose.y, pose.z)
      existing.group.rotation.y = pose.yaw
    } else {
      buildBasementHatch(id, `${pose.spec.name.toUpperCase()} CELLAR`, pose.x, pose.y, pose.z, pose.yaw)
    }
  }
  // ---- things from the workshop
  const things = new Map(), wanted = new Set(), lookOf = t => [t.item, t.seed, t.detail].join('/')
  function putThing(t, result) {
    drop(things, t.id)
    const m = meshOf(result); cast(m); m.position.set(t.x, t.y - .03, t.z); m.rotation.y = t.yaw; if (t.item === 'arch') m.scale.setScalar(.92)
    m.userData.thing = t.id; m.userData.own = true; m.userData.look = lookOf(t); m.geometry.computeBoundingBox(); scene.add(m); things.set(t.id, m)
    syncHouseHatch(t)
  }
  function drop(map, id) {
    if (map === things) removeBasementHatch('house-' + id)
    const m = map.get(id); if (!m) return; m.traverse(o => { if (o.isMesh && !shared.has(o.geometry)) o.geometry.dispose(); if (o.userData.own) { o.material.map?.dispose(); o.material.dispose() } }); m.removeFromParent(); map.delete(id)
  }
  // ---- pinned instruments
  const pins = new Map(), cap = new THREE.CylinderGeometry(.24, .26, .12, 20), ring = new THREE.TorusGeometry(.5, .05, 8, 40), hand = new THREE.BoxGeometry(.045, .42, .03).translate(0, .19, 0), shared = new Set([box, sheet, cap, ring, hand])
  function putPin(p) {
    drop(pins, p.id)
    const g = new THREE.Group(); g.position.set(p.x, p.y, p.z); g.rotation.y = p.yaw; g.userData.pin = p.id
    if (p.widget === 'button') { stick(g, metal, 0, .45, 0, .55, .9, .55); const b = new THREE.Mesh(cap, new THREE.MeshStandardMaterial({color: '#ff3b5c', emissive: '#ff3b5c', emissiveIntensity: .8, roughness: .35})); b.position.y = .96; b.userData.own = true; g.add(b); g.userData.cap = b }
    else {
      stick(g, metal, 0, .6, 0, .12, 1.2, .12); stick(g, metal, 0, .05, 0, .6, .1, .5)
      const tex = label(p.title, p.widget === 'dial' ? {w: 256, h: 256, size: 64, middle: true} : {w: 512, h: 320, size: 40}), face = new THREE.Mesh(p.widget === 'dial' ? new THREE.CircleGeometry(.5, 40) : new THREE.PlaneGeometry(1.5, .94), new THREE.MeshBasicMaterial({map: tex, toneMapped: false}))
      face.position.set(0, 1.62, .07); face.userData.own = true; g.add(face); g.userData.tex = tex; g.userData.was = ''
      if (p.widget === 'dial') { const r = new THREE.Mesh(ring, gold); r.position.copy(face.position); g.add(r); const h = new THREE.Mesh(hand, new THREE.MeshBasicMaterial({color: '#ffc27a'})); h.position.set(0, 1.62, .1); h.userData.own = true; g.add(h); g.userData.hand = h }
      else stick(g, metal, 0, 1.62, 0, 1.62, 1.06, .1)
    }
    cast(g); scene.add(g); pins.set(p.id, g)
  }
  // ---- trophies on a shelf along the back wall of the house
  const shelf = new THREE.Group(), cup = new THREE.LatheGeometry([[0, 0], [.14, 0], [.13, .04], [.04, .08], [.04, .18], [.13, .24], [.17, .42], [.15, .42], [.1, .26], [0, .22]].map(([x, y]) => new THREE.Vector2(x, y)), 16); scene.add(shelf)
  stick(shelf, wood, 31.5, 5.35, 23.25, 11, .08, .5); stick(shelf, wood, 31.5, 6.25, 23.25, 11, .08, .5); cast(shelf)
  const cups = new THREE.InstancedMesh(cup, gold, 40); cups.castShadow = !lean; cups.frustumCulled = false; scene.add(cups)

  // ---- building sites: poles as big as the thing, and inside it as many cubes as the work is far
  const sites = new Map(), CUBES = 160, glow = new THREE.MeshStandardMaterial({color: '#8d7bd6', emissive: '#6f5ae0', emissiveIntensity: .6, roughness: .5})
  function site(j) {
    const [w, h, d] = catalogItem(j.item).size, g = new THREE.Group(), y = crew.ground(j.site.x, j.site.z), A = w / 2 + .3, B = d / 2 + .3, H = h + .4
    for (const x of [-A, A]) for (const z of [-B, B]) stick(g, wood, x, H / 2, z, .09, H, .09)
    for (let i = 1; i <= Math.ceil(H / 1.6); i++) for (const z of [-B, B]) stick(g, wood, 0, H * i / Math.ceil(H / 1.6) - .05, z, A * 2 + .3, .07, .16)
    const n = Math.cbrt(w * h * d / CUBES), a = Math.max(1, Math.round(w / n)), c = Math.max(1, Math.round(d / n)), cubes = new THREE.InstancedMesh(box, glow, CUBES), o = new THREE.Object3D(), rows = Math.ceil(CUBES / a / c)
    for (let i = 0; i < CUBES; i++) { o.position.set((i % a + .5) / a * w - w / 2, (Math.floor(i / a / c) + .5) / rows * h, (Math.floor(i / a) % c + .5) / c * d - d / 2); o.scale.set(w / a * .8, h / rows * .8, d / c * .8); o.updateMatrix(); cubes.setMatrixAt(i, o.matrix) }
    cubes.count = 0; cubes.frustumCulled = false; g.add(cubes); g.userData.cubes = cubes; g.position.set(j.site.x, y, j.site.z); g.rotation.y = j.extra.yaw ?? 0; g.userData.job = j; cast(g); scene.add(g); sites.set(j.id, g)
  }

  // ---- the air fight, seen: shock rings, pressure lines, symbol trails, craters
  const here = o => V(o.x - offsetVec.x, o.y - offsetVec.y, o.z - offsetVec.z), SKY = SKY_SPELL.colour, UP = V(0, 1, 0), inYard = (x, z) => x > -3 && x < 67 && z > -3 && z < 67
  function shock(at, dir, r, colour, secs = .38) {
    const g = new THREE.CylinderGeometry(1, 1, .22, 48, 1, true), turn = new THREE.Quaternion().setFromUnitVectors(UP, V(dir.x, dir.y, dir.z).normalize())
    spellFX.part(g, 'wave', colour, secs, (k, m) => { const s = r * (1 - (1 - k) ** 3) + .1; m.position.copy(at); m.quaternion.copy(turn); m.scale.set(s, r * .5, s) }, {second: '#ffffff', fade: k => 1.5 * (1 - k)})
  }
  const often = (dt, rate) => Math.random() < dt * rate
  function skyFx(name, at, o = {}) {
    if (!spellFX) return
    const p = at && here(at), tint = o.foe?.arch?.color ?? SKY
    switch (name) {
      case 'takeoff': spellFX.ring(p, 11, SKY, .8); shock(p, UP, 7, SKY, .6); spellFX.burst(p, 90, SKY, {force: 13}); spellFX.flash(p, SKY, 700); dust(at, 26); break
      case 'land': spellFX.ring(p, 6, '#9fe8c0', .8); break
      case 'hit': spellFX.burst(p, 16, '#fff1c8', {force: 9, life: .5}); break
      case 'boom': shock(p, o.dir, 4 + o.power * 1.6, '#ffe6b0'); spellFX.burst(p, 40 + o.power * 16, tint, {force: 12 + o.power * 2, life: .9}); spellFX.flash(p, '#ffd9a0', 300 + o.power * 160); cloth.impulse(V(at.x, at.y, at.z), 7, 10); break
      case 'vanish': spellFX.burst(p, 34, '#dfe6ff', {force: 3, life: .4, fall: 0}); break
      case 'dash': shock(p, UP, 3, '#ffffff', .25); break
      case 'speed': if (often(o.dt, 90)) { const n = Math.hypot(o.v.x, o.v.y, o.v.z) || 1, d = V(o.v.x / n, o.v.y / n, o.v.z / n), a = V(Math.random() - .5, Math.random() - .5, Math.random() - .5).cross(d).normalize().multiplyScalar(2 + Math.random() * 4); spellFX.spark(p.clone().addScaledVector(d, 13).add(a), d.multiplyScalar(-14), Math.random() < .5 ? '#ffffff' : SKY, {life: .5, size: .3, fall: 0}) } break
      case 'dust': if (air.inPool(at.x, at.z)) air.stir(at.x, at.z, 1.6); else dust(at, 3); break
      case 'aura': if (often(o.dt, 70)) { const a = Math.random() * 6.28, r = 1.3 + Math.random(); spellFX.spark(p.clone().add(V(Math.cos(a) * r, -1.4, Math.sin(a) * r)), V(0, 5 + Math.random() * 5, 0), Math.random() < .3 ? '#ffffff' : SKY, {life: .6, size: .34, fall: -2}) } break
      case 'full': spellFX.flash(p, '#ffffff', 900); shock(p, UP, 3.4, '#fff4c8', .3); break
      case 'gather': if (often(o.dt, 46)) { const a = Math.random() * 6.28, r = 2 + o.foe.arch.height * .5, q = V(Math.cos(a) * r, (Math.random() - .5) * r, Math.sin(a) * r); spellFX.spark(p.clone().add(q), q.multiplyScalar(-2.2), o.beam ? '#ff7a5c' : tint, {life: .45, size: .4, fall: 0}) } break
      case 'swing': spellFX.burst(p, 8, tint, {force: 5, life: .4}); break
      case 'shot': spellFX.ball(p, .55, SKY, Math.max(.08, o.secs), {second: '#ffffff', path: k => p.clone().lerp(here(o.to()), k), grow: () => 1}); break
      case 'pop': spellFX.burst(p, 22, SKY, {force: 8, life: .6}); spellFX.flash(p, SKY, 260); break
      case 'beam': case 'foebeam': { const to = here(o.to), c = name === 'beam' ? SKY : '#ff7a5c'; spellFX.beam(p.clone().add(V(0, -.5, 0)), to, name === 'beam' ? 1.1 : .8, c, .55, {second: '#ffffff'}); spellFX.burst(to, 60, c, {force: 13}); spellFX.flash(to, c, 800); break }
      case 'clash': if (often(1, .5)) { spellFX.burst(p, 10, '#fff4c8', {force: 11, life: .4}); if (o.kind === 'beam' && often(1, .5)) { spellFX.beam(here(o.from), p, .8, SKY, .16, {grow: .01}); spellFX.beam(here(o.to), p, .8, '#ff7a5c', .16, {grow: .01}) } } break
      case 'block': shock(p, UP, 2.4, '#bfe4ff', .25); spellFX.burst(p, 14, '#bfe4ff', {force: 6, life: .4}); break
      case 'through': dust(at, 8); spellFX.burst(p, 26, '#d8c8b0', {force: 12, fall: 12}); break
      case 'crater': { const r = 2.6 + o.power * 2.6; if (!inYard(at.x, at.z)) arenaWorld.crater(p.x, p.z, r, r * .3, .3); smash({x: at.x, y: at.y + 1, z: at.z}, r + 1, 12 * o.power); spellFX.ring(p, r * 2.6, '#ffe6b0', .8); spellFX.burst(p, 90, '#c8b08c', {force: 15}); dust(at, 24); break }
      case 'sense': spellFX.ring(p, 30, '#8fe8ff', 1.1, {height: 5}); break
      case 'knock': case 'recover': spellFX.burst(p, 18, '#ffffff', {force: 7, life: .4}); break
      case 'empty': spellFX.burst(p, 4, '#777788', {force: 2, life: .4}); break
    }
  }
  function dust(at, n) { const p = here(at); for (let i = 0; i < n; i++) { const a = Math.random() * 6.28, r = 1.5 + Math.random() * 4; spellFX.spark(p.clone().add(V(Math.cos(a), .2, Math.sin(a))), V(Math.cos(a) * r, .6 + Math.random() * 1.6, Math.sin(a) * r), '#b8a68c', {life: 1.2 + Math.random(), size: .5, fall: -.2, dust: 1}) } }
  /** How far, 0..1, one sees from a to b: ground, the room's blocks and the buildings stand in the way. */
  function sightClear(a, b) {
    const d = {x: b.x - a.x, y: b.y - a.y, z: b.z - a.z}, far = Math.hypot(d.x, d.y, d.z) || 1, P = arenaWorld.pieces; let free = 1
    const wall = look(room, a, {x: d.x / far, y: d.y / far, z: d.z / far}, far); if (wall) free = wall.t / far
    for (let k = .1; k < free; k += .1) if (a.y + d.y * k < worldGround(a.x + d.x * k, a.z + d.z * k) + .15) free = k - .1
    const o = here(a), inv = [1 / (d.x || 1e-9), 1 / (d.y || 1e-9), 1 / (d.z || 1e-9)], from = [o.x, o.y, o.z]
    for (let i = 0; i < P.count; i++) {
      if (P.state[i] % 2) continue                                              // what flies about does not count
      let lo = 0, hi = free
      for (let n = 0; n < 3 && lo <= hi; n++) { const h = P.size[i * 3 + n] / 2 + .1, c = P.pos[i * 3 + n] - from[n], u = (c - h) * inv[n], w = (c + h) * inv[n]; lo = Math.max(lo, Math.min(u, w)); hi = Math.min(hi, Math.max(u, w)) }
      if (lo <= hi && lo > 0) free = lo
    }
    return Math.max(0, free)
  }
  /** Buildings give way. World measures in, broken blocks out. */
  function openGround(x, z, r) {
    const eight = Array.from({length: 8}, (_, i) => [x + Math.cos(i * Math.PI / 4) * r, z + Math.sin(i * Math.PI / 4) * r]), yard = [[x, z], ...eight].map(p => inYard(...p))
    if (yard.every(Boolean)) return [[x, z], ...eight].every(p => room.top(...p) === FLOOR)
    if (yard.some(Boolean)) return false
    const g = worldGround(x, z), p = here({x, y: g, z}), P = arenaWorld.pieces; if (eight.some(e => Math.abs(worldGround(...e) - g) > .16)) return false
    for (const w of arenaWorld.waters) if (Math.hypot(w.position.x - p.x, w.position.z - p.z) < w.geometry.parameters.radius + r) return false
    for (let i = 0; i < P.count; i++) { const o = i * 3; if (P.pos[o + 1] - P.size[o + 1] / 2 < p.y + 3 && Math.hypot(P.pos[o] - p.x, P.pos[o + 2] - p.z) < r + Math.hypot(P.size[o], P.size[o + 2]) / 2) return false }
    return true
  }
  function smash(at, r, force) { const p = here(at), n = arenaWorld.pieces.blast(p.x, p.y, p.z, r, force); if (n) onShake?.(Math.min(.5, .12 + n * .03)); return n }

  const near = [], ray = new THREE.Raycaster()
  let stale = true, lamp = 0
  const api = {
    place, scene, crew, things, pins, portals, burst, wanted,
    /** Lamps that are not blocks: main.js says which are lit. */
    lamps: () => [],
    /** Room to stand on open ground: nothing built, no water, no slope. */
    openGround,
    arenaWorld, spellFX, skyFx, smash, himself, sightClear, worldGround, worldBounds: BASE_WORLD_BOUNDS,
    biomeLayer, cityNeon, cloth, air, billboards, coaches, citizens, gtaMonsters, viewmodel, critters, bugs,
    get biomeId() { return currentBiomeId },
    get isNight() { return isNightMode },
    setBiome,
    setTimeOfDay,
    /** Boosts PBR reflections & directional shadow contrast when the AAA Realistic filter is active. */
    setAaaLighting(on) {
      place.envIntensity = on ? 0.85 : 0.45
      if (place.scene) place.scene.environmentIntensity = place.envIntensity
      place.sun.shadow.bias = on ? -0.00035 : -0.0006
      place.sun.shadow.normalBias = on ? 0.032 : 0.05
    },
    hasPunchTarget(origin, forward) {
      return gtaMonsters.hasTargetNear(origin, forward) || citizens.hasTargetNear(origin, forward) || coaches.hasTargetNear(origin, forward)
    },
    /** The arm goes out; onContact when the fist is there. */
    swing(onContact) {
      const now = performance.now()
      punchAnim.combo = (now - punchAnim.lastAt < 950) ? (punchAnim.combo % 3) + 1 : 1
      punchAnim.lastAt = now
      viewmodel.triggerPunch(punchAnim.combo, 1, onContact)
      return punchAnim.combo
    },
    /** The fist is there: whom does it meet? */
    punch(origin, forward) {
      cloth.impulse(localAt.copy(origin).addScaledVector(forward, 1.4), 1.9, 5.5)
      air.stir(origin.x + forward.x * 1.8, origin.z + forward.z * 1.8, 1)
      const mobHit = gtaMonsters.punch(origin, forward, {combo: punchAnim.combo})
      if (mobHit) {
        onShake?.(punchAnim.combo >= 3 ? 0.42 : 0.22)
        return {target: 'monster', combo: punchAnim.combo, ...mobHit}
      }
      const citHit = citizens.punch(origin, forward, {combo: punchAnim.combo}) ?? coaches.punch(origin, forward, {combo: punchAnim.combo})
      if (citHit) {
        gtaMonsters.addHeat(citHit.heatDelta, citHit.ko ? 'citizen_ko' : 'citizen_punch', origin)
        onShake?.(citHit.ko ? 0.38 : 0.20)
        return {target: 'citizen', combo: punchAnim.combo, ...citHit}
      }
      return {hit: false, combo: punchAnim.combo}
    },
    castSpell(spellId, {from, at, power = 1, clearRings = true} = {}) {
      if (!spellFX || !SPELLS[spellId]) return false
      const chainLen = viewmodel.getSequence('right').length + viewmodel.getSequence('left').length
      const scaledPower = power * (1 + Math.min(4, Math.max(0, chainLen - 1)) * 0.16)
      localFrom.copy(from).sub(offsetVec)
      localAt.copy(at).sub(offsetVec)
      spellFX.release(spellId, {from: localFrom.clone(), at: localAt.clone(), power: scaledPower})
      viewmodel.triggerCastRelease('both', {clearAfter: clearRings})
      gtaMonsters.addHeat(heatForSpell(spellId), `spell:${spellId}`, from)
      return true
    },
    resetArena() {
      spellFX?.clear()
      arenaWorld.reset()
      citizens.reset()
      coaches.reset()
      gtaMonsters.reset()
      viewmodel.clearRings()
      biomeLayer.applyBiome(currentBiomeId)
    },
    getAsciiSettings() {
      const spec = getBiomeSpec(currentBiomeId)
      return {
        enabled: true,
        cellWidth: 6.0,
        cellHeight: 9.0,
        blackThreshold: spec.ascii.blackThreshold,
        contrast: spec.ascii.contrast,
        colorQuantize: spec.ascii.colorQuantize,
        shadowTint: spec.ascii.shadowTint,
        fogColor: spec.sky.fog,
        atmosFog: 0.46,
        depthNear: 14.0,
        depthFar: 42.0,
      }
    },
    /** Something in the room changed: only what differs is made anew. */
    changed(command) {
      const kind = command?.cmd.split('.')[0]
      if (!command || kind.startsWith('block')) stale = true
      if (!command || kind === 'thing') { for (const id of [...things.keys()]) if (!room.lists.things.some(t => t.id === id)) drop(things, id); for (const t of room.lists.things) { const m = things.get(t.id); if (m) { m.position.set(t.x, t.y - .03, t.z); m.rotation.y = t.yaw; syncHouseHatch(t) } if (m?.userData.look !== lookOf(t)) wanted.add(t.id) } }
      if (!command || kind === 'pin') { for (const id of [...pins.keys()]) if (!room.lists.pins.some(p => p.id === id)) drop(pins, id); for (const p of room.lists.pins) if (!pins.has(p.id) || command?.id === p.id) putPin(p) }
      if (!command || kind === 'temple') { for (const [g, m] of portals) if (!room.lists.temples.some(t => t.god === g)) { m.material.dispose(); m.removeFromParent(); portals.delete(g) } for (const t of room.lists.temples) if (!portals.has(t.god)) portal(t.god) }
      if (!command || kind === 'trophy') { const list = room.lists.trophies.slice(-40); list.forEach((_, i) => { o3.position.set(26.6 + i % 20 * .52, i < 20 ? 6.3 : 5.4, 23.25); o3.rotation.set(0, 0, 0); o3.scale.setScalar(1); o3.updateMatrix(); cups.setMatrixAt(i, o3.matrix) }); cups.count = list.length; cups.instanceMatrix.needsUpdate = true; syncWingHatches() }
    },
    putThing,
    basementEntrances,
    nearBasementEntrance(p, radius = 2.0) {
      for (const entry of basementEntrances.values()) {
        if (Math.abs(p.y - entry.y) < 1.8 && Math.hypot(p.x - entry.x, p.z - entry.z) <= radius) return entry
      }
      return null
    },
    crates(n) { crates.forEach(([c, l], i) => { c.visible = n !== null && i < n; l.visible = !c.visible }) },
    /** reading: what a dial or a monitor shows. {value: 0..1 | null, text, lines} */
    read(reading) {
      for (const p of room.lists.pins) {
        const g = pins.get(p.id); if (!g?.userData.tex) continue
        const r = reading(p), mark = r.text + (r.lines ?? []).join()
        if (g.userData.hand) g.userData.hand.rotation.z = r.value === null ? 2.4 : 2.2 - 4.4 * r.value
        if (mark !== g.userData.was) { g.userData.was = mark; p.widget === 'dial' ? g.userData.tex.write(' ', ' ', r.text) : g.userData.tex.write(p.title, ...(r.lines ?? [r.text])) }
      }
    },
    sites(jobs) {
      const open = jobs.filter(j => j.source === 'forge' && (j.state === 'queued' || j.state === 'running') && !j.extra.again)
      for (const [id, g] of sites) if (!open.includes(g.userData.job)) { g.userData.cubes.dispose(); g.removeFromParent(); sites.delete(id) }
      for (const j of open) { if (!sites.has(j.id)) site(j); sites.get(j.id).userData.cubes.count = Math.round(j.progress * CUBES) }
    },
    /** What he looks at and could use, nearest first; blocks are asked separately. */
    look(camera, far) {
      ray.set(camera.position, camera.getWorldDirection(V())); ray.near = 0; ray.far = far; near.length = 0
      near.push(...things.values(), ...pins.values(), ...portals.values(), ...[...basementEntrances.values()].map(e => e.group), ...crew.bots.map(b => b.hit))
      // Broad test first: a baked thing has many triangles.
      const hit = ray.intersectObjects(near.filter(m => m.getWorldPosition(o3.position).distanceTo(camera.position) < far + 3), true)[0]
      let o = hit?.object
      while (o && !(o.userData.thing || o.userData.pin || o.userData.portal || o.userData.basementHatch || o.userData.bot)) o = o.parent
      return o ? {...o.userData, t: hit.distance, at: hit.point} : null
    },
    /** Furniture stands in the way. */
    push(p) { for (const t of room.lists.things) { if (t.item === 'arch' || !things.has(t.id) || Math.abs(t.y - p.y) > 1.6) continue; const r = catalogItem(t.item).foot * .7 + .3, dx = p.x - t.x, dz = p.z - t.z, d = Math.hypot(dx, dz); if (d < r && d > .01) { const x = t.x + dx / d * r, z = t.z + dz / d * r; if (!room.solid(Math.floor(x), Math.floor(p.y), Math.floor(z)) && !room.solid(Math.floor(x), Math.floor(p.y + 1.5), Math.floor(z))) { p.x = x; p.z = z } } } },
    /** Through which portal somebody at p steps, if any. */
    through(p) { for (const [g, m] of portals) if (Math.abs(p.y - FLOOR) < 1.2 && Math.hypot(p.x - m.position.x, p.z - m.position.z) < .75) return g; return null },
    update(dt, eye, {speed, still, real = dt, guard = null, walkSpeed = 0, yaw = 0, pitch = 0, headLean = null, pilot = null, flying = null, strafe = 0}) {
      if (stale) { stale = false; blocks.build(); crew.relay() }
      if (still !== 'all') { place.time.value += dt; gem.rotation.y += dt }
      crew.update(dt, {speed, eye, still})
      if (stage?.camera && eye.x < 5000) {
        arenaCamera.position.copy(stage.camera.position).sub(offsetVec)
        arenaCamera.quaternion.copy(stage.camera.quaternion)
        arenaCamera.fov = stage.camera.fov
        arenaCamera.aspect = stage.camera.aspect
        arenaCamera.updateMatrixWorld()
        arenaCamera.updateProjectionMatrix()
        place.sun.target.position.set(eye.x, FLOOR, eye.z)
        place.sun.position.set(eye.x + 40, FLOOR + 56, eye.z + 45)
        arenaClock.time += dt
        localFocus.copy(eye).sub(offsetVec)
        spellFX?.update(dt, real)
        arenaWorld.update(dt, localFocus)
        arenaWorld.tread([{x: localFocus.x, z: localFocus.z, r: 1.2}])
        biomeLayer.update(place.time.value)
        cityNeon.update(place.time.value)
        citizens.update(dt, eye, {frozen: still === 'all', guard})
        coaches.update(dt, eye, {frozen: still === 'all'})
        billboards.update(still === 'all' ? 0 : dt, localFocus, stage.camera.projectionMatrix.elements[5] * (stage.post?.size?.value.y ?? 720) / 2)
        gtaMonsters.update(dt, eye, {frozen: still === 'all', guard, pilot})
        const walkers = [{x: eye.x, y: eye.y - .3, z: eye.z, r: .62}, {x: eye.x, y: eye.y - 1.1, z: eye.z, r: .5}]
        for (const a of citizens.agents) if (a.root) walkers.push({x: a.x, y: a.y + 1.1, z: a.z, r: .42})
        for (const a of coaches.agents) walkers.push({x: a.x, y: a.y + a.height * .5, z: a.z, r: a.legs === 4 ? .8 : .45})
        // Who stands in water or mist: symbols part round him, and a step on the water sends out a ring.
        wet.length = 0
        for (const w of walkers) if (w !== walkers[0]) { const d = Math.hypot(w.x - eye.x, w.z - eye.z); if (d < 40) wet.push({x: w.x, y: w.y, z: w.z, r: w.r, d}) }
        for (const m of gtaMonsters.active) wet.push({x: m.x, y: m.y + m.arch.height * .4, z: m.z, r: m.arch.height * .3, d: Math.hypot(m.x - eye.x, m.z - eye.z)})
        wet.sort((a, b) => a.d - b.d); air.walkers(wet)
        if (still !== 'all' && (steps += dt) > .42) { steps = 0; const w = wet[Math.floor(Math.random() * Math.min(4, wet.length))]; if (walkSpeed > .1 && air.inPool(eye.x, eye.z)) air.stir(eye.x, eye.z, .55); else if (w && w.d && air.inPool(w.x, w.z)) air.stir(w.x, w.z, .4) }
        air.follow(eye.x, worldGround(eye.x, eye.z), eye.z)
        lampsNear.reset(eye)
        for (const l of cityNeon.lampHeads) lampsNear.add(l.x + offsetVec.x, l.y + offsetVec.y, l.z + offsetVec.z, isNightMode ? .55 : .2, l.colour)
        for (const l of billboards.heads) if (l.on) lampsNear.add(l.x + offsetVec.x, l.y + offsetVec.y, l.z + offsetVec.z, l.power * (isNightMode ? 1 : .4), l.colour)
        for (const l of blocks.lanterns) lampsNear.add(l.x, l.y, l.z, .4, '#ffc27a')
        air.lamps(lampsNear.items)
        cloth.update(dt, stage.camera.position, {walkers, frozen: still === 'all', ratio: stage.ratio ?? 1, pxPerMetreAtOne: stage.camera.projectionMatrix.elements[5] * (stage.post?.size?.value.y ?? 720) / 2})
        critters.update(dt, eye, still === 'all')
        bugs.update(dt, still === 'all')
        playerLantern.position.set(eye.x, eye.y + 0.35, eye.z)

        const yawDelta = yaw - prevYaw, pitchDelta = pitch - prevPitch
        prevYaw = yaw; prevPitch = pitch
        viewmodel.update(real, {walkSpeed, yawDelta, pitchDelta, headLean, flying, strafe, guarding: Boolean(typeof guard === 'function' && guard())})
      }
      if ((lamp -= dt) < 0) {
        lamp = .3
        pointLights.reset(eye)
        for (const l of blocks.lanterns) pointLights.add(l.x, l.y, l.z, 34, l.colour)
        for (const l of api.lamps()) pointLights.add(l.x, l.y, l.z, 34, l.colour)
        lights.forEach((light, i) => {
          const at = pointLights.items[i]
          light.color.set(at?.colour ?? '#ffc27a')
          light.visible = true
          light.intensity = at?.power ?? 0
          if (at) light.position.copy(at).y -= .7
        })
      }
    },
  }
  crew.relay(); api.crates(null)
  return api
}
