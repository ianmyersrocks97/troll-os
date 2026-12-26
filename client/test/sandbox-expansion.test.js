import test from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {join} from 'node:path'
import {pathToFileURL} from 'node:url'

import {
  MYR5_FINISHES,
  resolveFinishParams,
  createMyr5Material,
  disposeMyr5ShadingCache,
} from '../src/world/sandbox/myr5-shading.js'
import {CITY_CITIZEN_SPECS, prepareCitizenPack, createCityCitizens} from '../src/world/sandbox/city-citizens.js'
import {
  WANTED_TIERS,
  MONSTER_ARCHETYPES,
  wantedTierForHeat,
  heatForSpell,
  formatWantedStars,
  createGtaMonsters,
} from '../src/world/sandbox/gta-monsters.js'
import {BIOME_ORDER, BIOME_SPECS, TOPPER_STYLES, validateBiomeSpec} from '../src/world/sandbox/biome-specs.js'
import {buildStyleBuildingTopper, createBiomeLayer} from '../src/world/sandbox/skyscraper-toppers.js'
import {HEXGENIE_NEON_PALETTE, createCityNeonDressing} from '../src/world/sandbox/city-neon.js'
import {PIXEL_CRITTER_SPECIES, createDistantPixelCritters, createAmbientBugs} from '../src/world/sandbox/ambient-critters.js'
import {ASCII_MATERIAL_ROWS, ASCII_MATERIAL_ALPHA, tagAsciiMaterial, REALM_PRESS_FRAGMENT} from '../../scaffold/interface/genesis/arena/realm-ascii-shader.mjs'
import {cityBlocks, groundOf} from '../../scaffold/interface/genesis/arena/layout.mjs'
import {TITANS} from '../../scaffold/interface/genesis/arena/clips.mjs'

const threePath = join(process.env.CITY_ROOT || 'D:/hive-work/city-pin-b42edd3', 'node_modules/three/build/three.module.js')
const THREE = await import(pathToFileURL(threePath).href)

test('Clean untextured shiny vs matte PBR shading uses zero textures and stays in unified ASCII by default', () => {
  for (const finish of MYR5_FINISHES) {
    const p = resolveFinishParams(finish)
    assert.ok(p.roughness > 0 && p.roughness <= 1)
    assert.ok(p.metalness >= 0 && p.metalness <= 1)
  }

  const matte = createMyr5Material(THREE, {primary: '#c97b63', finish: 'matte'})
  const shiny = createMyr5Material(THREE, {primary: '#58b4e8', finish: 'polished-metal'})

  for (const mat of [matte, shiny]) {
    assert.equal(mat.map, null, 'must not attach diffuse bitmap/procedural texture')
    assert.equal(mat.bumpMap, null, 'must not attach bump texture')
    assert.equal(mat.roughnessMap, null, 'must not attach roughness texture')
    assert.equal(mat.normalMap, null, 'must not attach normal texture')
    assert.equal(mat.emissiveMap, null, 'must not attach emissive texture')
    assert.equal(mat.userData.asciiClarityMarked, undefined, 'unified ASCII must not tag clarity pull-out by default')
  }
  assert.ok(matte.roughness > 0.75 && matte.metalness < 0.15, 'matte material must be matte')
  assert.ok(shiny.roughness < 0.25 && shiny.metalness > 0.75, 'shiny metallic material must be shiny')
  disposeMyr5ShadingCache()
})

test('Sculpted City Citizens preserve normal multi-tone shading, hide held items without distorting geometry, and support full GTA loop', () => {
  assert.ok(CITY_CITIZEN_SPECS.length >= 12)
  const root = new THREE.Group()
  const bodyGeo = new THREE.BoxGeometry(0.6, 1.8, 0.4)
  const origMat = new THREE.MeshStandardMaterial({color: '#d9a484'})
  const bodyMesh = new THREE.Mesh(bodyGeo, origMat)
  const itemMesh = new THREE.Mesh(new THREE.BoxGeometry(0.1, 1.4, 0.1), new THREE.MeshStandardMaterial())
  itemMesh.userData.item = true
  root.add(bodyMesh, itemMesh)

  const beforeVerts = Float32Array.from(bodyGeo.attributes.position.array)
  const stats = prepareCitizenPack(root, false)
  assert.equal(itemMesh.visible, false, 'held weapon/item must be hidden')
  assert.equal(stats.itemsHidden, 1)
  assert.equal(stats.meshesStyled, 1)
  assert.equal(bodyMesh.material, origMat, 'must preserve normal multi-tone character materials rather than flattening to one block color')
  assert.equal(origMat.userData.asciiMaterialKind, 'character', 'citizen material must be tagged for character ASCII alphabet')
  assert.equal(origMat.userData.asciiKeyed, true, 'citizen material must get normal ASCII key+rim lighting')
  assert.deepEqual(bodyGeo.attributes.position.array, beforeVerts, 'must never squash or distort sculpted vertices')

  // Test GTA punch combo -> stagger -> flee/fight -> KO + spell blast
  const scene = new THREE.Scene()
  const citizens = createCityCitizens({THREE, scene, ground: () => 4.0, lean: false})
  assert.equal(citizens.agents.length, CITY_CITIZEN_SPECS.length)

  const target = citizens.agents[0]
  target.x = 0; target.z = -2.2; target.y = 4.0
  const origin = new THREE.Vector3(0, 5.2, 0)
  const forward = new THREE.Vector3(0, 0, -1)

  const hit1 = citizens.punch(origin, forward, {combo: 1})
  assert.ok(hit1 && hit1.hit && !hit1.ko, 'first jab should stagger citizen')
  assert.equal(target.state, 'stagger')
  assert.ok(hit1.heatDelta > 0, 'punching citizen must raise chaos heat')

  const hit2 = citizens.punch(origin, forward, {combo: 3})
  assert.ok(hit2 && hit2.hit && hit2.ko, 'heavy combo finisher should KO citizen')
  assert.equal(target.state, 'ko')

  // Spell blast should launch nearby citizens
  citizens.agents[1].x = 10; citizens.agents[1].z = 10; citizens.agents[1].y = 4.0
  const blastRes = citizens.blast(new THREE.Vector3(10.5, 4.5, 10.5), 6, 14)
  assert.ok(blastRes.hits >= 1 && blastRes.kos >= 1)
  assert.equal(citizens.agents[1].state, 'ko')

  citizens.dispose()
  bodyGeo.dispose(); itemMesh.geometry.dispose()
  disposeMyr5ShadingCache()
})

test('GTA Escalating Wanted Heat brings progressively bigger sculpted 3D monsters as abilities escalate', () => {
  assert.equal(WANTED_TIERS.length, 6)
  for (const id of Object.keys(TITANS)) assert.ok(MONSTER_ARCHETYPES[id], id)
  assert.equal(wantedTierForHeat(0).stars, 0)
  assert.equal(wantedTierForHeat(15).stars, 1)
  assert.equal(wantedTierForHeat(35).stars, 2)
  assert.equal(wantedTierForHeat(55).stars, 3)
  assert.equal(wantedTierForHeat(76).stars, 4)
  assert.equal(wantedTierForHeat(95).stars, 5)
  assert.equal(formatWantedStars(3), '★★★☆☆')
  assert.ok(heatForSpell('genie.purple') > heatForSpell('genie.cleave'))

  const scene = new THREE.Scene()
  const changes = []
  const mobs = createGtaMonsters({
    THREE,
    scene,
    ground: () => 4.0,
    onWantedChange: e => changes.push(e.stars),
    lean: false,
  })
  assert.equal(mobs.stars, 0)
  assert.equal(mobs.count, 0)

  const playerPos = new THREE.Vector3(-40, 4, -11)
  // Cast abilities repeatedly -> stars climb 0 -> 1 -> 2 -> 3 -> 4 -> 5 and monsters pour in!
  mobs.addHeat(heatForSpell('genie.cleave'), 'spell:cleave', playerPos)
  assert.equal(mobs.stars, 1)
  assert.ok(mobs.count >= 1, '1★ must immediately summon a street monster')

  mobs.addHeat(heatForSpell('genie.purple'), 'spell:purple', playerPos)
  mobs.addHeat(heatForSpell('genie.purple'), 'spell:purple', playerPos)
  assert.ok(mobs.stars >= 3, `expected >=3★ after heavy spells, got ${mobs.stars}`)

  mobs.addHeat(45, 'spell:domain', playerPos)
  assert.equal(mobs.stars, 5)
  // Let spawn timer tick to populate tier-5 wave
  for (let i = 0; i < 40; i++) mobs.update(0.25, playerPos, {frozen: false})
  assert.ok(mobs.count >= 4, `expected escalating monster wave at 5★, got ${mobs.count}`)

  // Verify player can punch & spell-blast monsters
  const targetMob = mobs.active.find(m => !m.dying)
  targetMob.x = -40; targetMob.z = -14; targetMob.y = 4.0
  const pHit = mobs.punch(new THREE.Vector3(-40, 5.2, -11), new THREE.Vector3(0, 0, -1), {combo: 3})
  assert.ok(pHit && pHit.hit, 'player must be able to punch monsters')
  const bHit = mobs.blast(new THREE.Vector3(-40, 4.5, -14), 8, 16, 30)
  assert.ok(bHit.hits >= 1 && bHit.kills >= 1, 'spells must kill monsters')

  mobs.reset()
  assert.equal(mobs.stars, 0)
  assert.equal(mobs.count, 0)
  mobs.dispose()
  disposeMyr5ShadingCache()
})

test('Alien Biome specs & 12 Skyscraper Toppers align flush on all towers without breaking Classic', () => {
  assert.equal(BIOME_ORDER.length, 7)
  const allUsedToppers = new Set()
  for (const id of BIOME_ORDER) {
    const spec = BIOME_SPECS[id]
    const v = validateBiomeSpec(spec)
    assert.equal(v.ok, true, `${id} failed validation: ${v.errors.join(', ')}`)
    for (const t of spec.city.topperStyles) allUsedToppers.add(t)
  }
  assert.equal(allUsedToppers.size, TOPPER_STYLES.length, 'all 12 style building toppers must be mounted across Alien Biomes')

  const track = []
  const dummyMat = new THREE.MeshBasicMaterial()
  const mats = {wall: dummyMat, trim: dummyMat, accent: dummyMat, glow: dummyMat}
  for (const style of TOPPER_STYLES) {
    const built = buildStyleBuildingTopper(THREE, style, mats, g => { track.push(g); return g })
    assert.ok(built.group.children.length > 0 && built.baseW > 0 && built.baseD > 0)
  }
  for (const g of track) g.dispose()
  dummyMat.dispose()

  const towers = []
  for (const b of cityBlocks(0)) {
    if (b.length >= 24) {
      let minX = Infinity, maxX = -Infinity, minZ = Infinity, maxZ = -Infinity, maxY = -Infinity
      for (const blk of b) {
        minX = Math.min(minX, blk.x - blk.w / 2); maxX = Math.max(maxX, blk.x + blk.w / 2)
        minZ = Math.min(minZ, blk.z - blk.d / 2); maxZ = Math.max(maxZ, blk.z + blk.d / 2)
        if (blk.kind !== 5 && blk.kind !== 4) maxY = Math.max(maxY, blk.y + blk.h / 2)
      }
      if (maxY >= 5.5) towers.push({cx: (minX + maxX) / 2, cz: (minZ + maxZ) / 2, w: maxX - minX, d: maxZ - minZ, topY: maxY, sampleIdx: towers.length})
    }
  }
  assert.ok(towers.length >= 12)
  const mockWorld = {
    group: new THREE.Group(),
    ground: groundOf(0),
    getCitySkyscrapers: () => towers,
    setBiomeColors: () => {},
    pieces: {state: new Uint8Array(towers.length)},
  }
  const layer = createBiomeLayer({THREE, parentGroup: mockWorld.group, arenaWorld: mockWorld, lean: false})
  assert.equal(layer.applyBiome('classic').toppers, 0)
  for (const alienId of ['xenon_crystal', 'crimson_mycelia', 'aether_reef', 'obsidian_volt', 'ember_forge', 'red_desert']) {
    const res = layer.applyBiome(alienId)
    assert.equal(res.toppers, towers.length)
    assert.ok(res.props >= 12)
  }

  // Physical HexGenieOS city neon tubes, projecting blade signs & kerb streetlamps
  assert.ok(HEXGENIE_NEON_PALETTE.crimson && HEXGENIE_NEON_PALETTE.cyan && HEXGENIE_NEON_PALETTE.gold)
  const neon = createCityNeonDressing({THREE, parentGroup: mockWorld.group, arenaWorld: mockWorld, lean: false})
  assert.equal(neon.towerCount, towers.length, 'must dress every city skyscraper with physical neon tubes & signs')
  assert.ok(neon.lampCount >= 10, 'must place physical kerb streetlamps around city plaza')
  assert.ok(neon.lightCount >= 4, 'must attach localized neon PointLights to streetlamps')
  neon.setTimeOfDay(true)
  neon.update(1.5)
  neon.setTimeOfDay(false)
  neon.update(2.5)
  neon.dispose()

  layer.dispose()
  disposeMyr5ShadingCache()
})

test('Multi-material ASCII symbol rows, depth-scaled LOD shader, distant coach pixel critters & ambient bugs', () => {
  assert.equal(ASCII_MATERIAL_ROWS.length, 6)
  for (const row of ASCII_MATERIAL_ROWS) {
    assert.equal(row.ramp.length, 12, `material row ${row.key} must have 12 density glyphs`)
    assert.equal(row.edges.length, 4, `material row ${row.key} must have 4 edge glyphs`)
    assert.ok(ASCII_MATERIAL_ALPHA[row.key] > 0.44 && ASCII_MATERIAL_ALPHA[row.key] <= 1.0)
  }
  assert.match(REALM_PRESS_FRAGMENT, /linearDepthAt\(/)
  assert.match(REALM_PRESS_FRAGMENT, /decodeMaterialRow\(/)
  assert.match(REALM_PRESS_FRAGMENT, /uDepthLod/)
  assert.match(REALM_PRESS_FRAGMENT, /uFogColor/)

  const m = new THREE.MeshStandardMaterial({color: '#fff'})
  tagAsciiMaterial(m, 'water')
  assert.equal(m.userData.asciiMaterialKind, 'water')
  assert.equal(m.userData.asciiMaterialAlpha, ASCII_MATERIAL_ALPHA.water)
  m.dispose()

  const scene = new THREE.Scene()
  const critters = createDistantPixelCritters({THREE, scene, ground: () => 4.0, lean: false})
  assert.equal(PIXEL_CRITTER_SPECIES.length, 6)
  assert.ok(critters.agents.length >= 20)
  critters.update(0.25, new THREE.Vector3(0, 6, 0), false)
  critters.setBiomeTint('#6ff0da')
  critters.dispose()

  const bugs = createAmbientBugs({THREE, scene, ground: () => 4.0, count: 60, lean: false})
  assert.equal(bugs.count, 60)
  bugs.update(0.25, false)
  bugs.setPalette('#5bf5ff', '#b87aff')
  bugs.dispose()
})

test('Unified 100% ASCII defaults & zero external network/fetch violations across all sandbox modules', () => {
  const files = [
    '../src/world/sandbox/myr5-shading.js',
    '../src/world/sandbox/city-citizens.js',
    '../src/world/sandbox/gta-monsters.js',
    '../src/world/sandbox/fp-viewmodel.js',
    '../src/world/sandbox/ambient-critters.js',
    '../src/world/sandbox/biome-specs.js',
    '../src/world/sandbox/skyscraper-toppers.js',
    '../src/world/sandbox/city-neon.js',
    '../src/world/sandbox/billboards.js',
    '../src/world/sandbox/coaches.js',
    '../src/world/sandbox/biome-life.js',
  ]
  for (const rel of files) {
    const src = readFileSync(join(import.meta.dirname, rel), 'utf8')
    assert.equal(/https?:\/\//i.test(src), false, `external URL in ${rel}`)
    assert.equal(/\bfetch\s*\(/i.test(src), false, `fetch() in ${rel}`)
  }
  const postSrc = readFileSync(join(import.meta.dirname, '../../scaffold/interface/genesis/arena/post.mjs'), 'utf8')
  assert.match(postSrc, /uSpellPullout:\s*\{value:\s*0\.0\}/)
  assert.match(postSrc, /uHeroPullout:\s*\{value:\s*0\.0\}/)
})
