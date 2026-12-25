import test from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {join} from 'node:path'
import {pathToFileURL} from 'node:url'

import {
  MYR5_FINISHES,
  MYR5_SURFACE_STYLES,
  sampleMyr5Surface,
  sampleMyr5PaletteTint,
  createMyr5Material,
  disposeMyr5ShadingCache,
} from '../src/world/sandbox/myr5-shading.js'
import {COACH_ROSTER, createCoachNPCs} from '../src/world/sandbox/coach-npcs.js'
import {RETRO_STYLES, generateRetroNpcDefinitions, createRetroNPCCrowd} from '../src/world/sandbox/retro-npcs.js'
import {GOD_CITIZEN_SPECS, stripAndTrimGodToCitizen} from '../src/world/sandbox/god-citizens.js'
import {BIOME_ORDER, BIOME_SPECS, TOPPER_STYLES, validateBiomeSpec} from '../src/world/sandbox/biome-specs.js'
import {buildStyleBuildingTopper, createBiomeLayer} from '../src/world/sandbox/skyscraper-toppers.js'
import {cityBlocks, groundOf} from '../../scaffold/interface/genesis/arena/layout.mjs'
import {tagClarityMaterial} from '../../scaffold/interface/genesis/arena/realm-ascii-shader.mjs'

const threePath = join(process.env.CITY_ROOT || 'D:/hive-work/city-pin-b42edd3', 'node_modules/three/build/three.module.js')
const THREE = await import(pathToFileURL(threePath).href)

test('Phase 1: Ported MyR5 shading system covers all finishes, surfaces & 50% cloth/hero clarity tagging', () => {
  for (const id of Object.values(MYR5_SURFACE_STYLES)) {
    const s = sampleMyr5Surface(id, 0.37, 0.61)
    assert.ok(s.height >= 0 && s.height <= 1)
    assert.ok(s.tint >= 0 && s.tint <= 1)
    assert.ok(s.rough >= 0 && s.rough <= 1)
  }
  for (const finish of MYR5_FINISHES) {
    const t = sampleMyr5PaletteTint(finish, 0.45, 0.25, 0.75, false)
    assert.ok(Number.isFinite(t) && t >= 0 && t <= 1)
  }

  const mat = createMyr5Material(THREE, {
    surfaceId: MYR5_SURFACE_STYLES.amethyst_facet,
    finish: 'glitter',
    primary: '#b97aff',
    secondary: '#2c174a',
    accent: '#80f5ff',
    clarity: true,
  })
  assert.ok(mat.isMeshPhysicalMaterial)
  assert.ok(mat.map && mat.bumpMap && mat.roughnessMap)
  assert.equal(mat.userData.asciiClarityMarked, true)

  const plain = new THREE.MeshStandardMaterial({color: '#fff'})
  tagClarityMaterial(plain, 0.40)
  assert.equal(plain.userData.asciiClarityMarked, true)
  plain.dispose()
  disposeMyr5ShadingCache()
})

test('Phase 1: Autonomous 3D Coach NPCs spawn all 8 MyR5 archetypes (including wildlife quadruped & flyer) with roaming & interaction', () => {
  const scene = new THREE.Scene()
  const coaches = createCoachNPCs({THREE, scene, ground: () => 4.0, lean: false})
  assert.equal(coaches.agents.length, COACH_ROSTER.length)
  assert.ok(coaches.agents.some(a => a.spec.archetype === 'quadruped'), 'must include wildlife quadruped coach variant')
  assert.ok(coaches.agents.some(a => a.spec.archetype === 'flyer'), 'must include flyer coach variant')

  const first = coaches.agents[0]
  const startX = first.x, startZ = first.z
  for (let i = 0; i < 40; i++) coaches.update(0.1, new THREE.Vector3(999, 4, 999), false)
  assert.ok(Math.hypot(first.x - startX, first.z - startZ) > 0.2, 'coaches must roam autonomously')

  const reply = coaches.interact(first.spec.id)
  assert.ok(reply && reply.message.length > 10, 'coach interaction hook must return coaching tip')
  coaches.dispose()
  disposeMyr5ShadingCache()
})

test('Phase 2: 64-Bit Retro NPC spawner creates 32 instanced NPCs across 8 styles & 3 families in <=6 draw calls', () => {
  const defs = generateRetroNpcDefinitions(32, 2026)
  assert.equal(defs.length, 32)
  assert.equal(new Set(defs.map(d => d.styleId)).size, RETRO_STYLES.length)
  assert.deepEqual([...new Set(defs.map(d => d.family))].sort(), ['alien', 'human', 'robot'])

  const scene = new THREE.Scene()
  const crowd = createRetroNPCCrowd({THREE, scene, ground: () => 4.0, count: 32, lean: false})
  assert.equal(crowd.distinctStyleCount, 8)
  const instancedMeshes = crowd.group.children.filter(c => c.isInstancedMesh)
  assert.ok(instancedMeshes.length <= 6 && instancedMeshes.length >= 4, `expected pooled InstancedMesh crowd, got ${instancedMeshes.length}`)
  crowd.update(0.25, new THREE.Vector3(32, 4, 45), false)
  crowd.dispose()
  disposeMyr5ShadingCache()
})

test('Phase 2B: God-Base Citizens strip held items and cut down unique hats & extensive 3D body shapes', () => {
  assert.ok(GOD_CITIZEN_SPECS.length >= 6)
  const root = new THREE.Group()
  // Simulated god body with tall hat peak (y = 2.6) and wide wings (x = ±1.4) + held item
  const bodyGeo = new THREE.BoxGeometry(2.8, 2.6, 1.2, 4, 6, 2)
  bodyGeo.translate(0, 1.3, 0)
  const bodyMesh = new THREE.Mesh(bodyGeo, new THREE.MeshStandardMaterial())
  bodyMesh.name = 'god-body'
  const itemMesh = new THREE.Mesh(new THREE.BoxGeometry(0.2, 1.5, 0.2), new THREE.MeshStandardMaterial())
  itemMesh.userData.item = true
  const hatNode = new THREE.Mesh(new THREE.ConeGeometry(0.6, 1.0, 6), new THREE.MeshStandardMaterial())
  hatNode.name = 'Odin_Hat'
  hatNode.position.set(0, 2.2, 0)
  root.add(bodyMesh, itemMesh, hatNode)

  const beforeBox = new THREE.Box3().setFromObject(bodyMesh)
  const stats = stripAndTrimGodToCitizen(THREE, root)
  root.updateMatrixWorld(true)
  const afterBox = new THREE.Box3().setFromObject(bodyMesh)

  assert.equal(itemMesh.visible, false, 'god-specific held items must be hidden')
  assert.ok(stats.itemsRemoved >= 1)
  assert.ok(stats.nodesTrimmed >= 1)
  assert.ok(stats.verticesClamped > 0, 'protruding hat/wing vertices must be cut down')
  assert.ok(hatNode.scale.x < 0.6, 'unique hat node must be shrunk down')
  assert.ok(afterBox.max.y < beforeBox.max.y - 0.15, 'tall hat/crown extent must be cut down')
  assert.ok(afterBox.max.x < beforeBox.max.x - 0.3, 'wide extensive body protrusion must be cut down')
  bodyGeo.dispose(); bodyMesh.geometry.dispose(); itemMesh.geometry.dispose(); hatNode.geometry.dispose()
})

test('Phase 3: Duplicated Alien Biome specs & Skyscraper Toppers align flush on all towers without breaking Classic', () => {
  assert.equal(BIOME_ORDER.length, 5)
  const allUsedToppers = new Set()
  for (const id of BIOME_ORDER) {
    const spec = BIOME_SPECS[id]
    const v = validateBiomeSpec(spec)
    assert.equal(v.ok, true, `${id} failed validation: ${v.errors.join(', ')}`)
    for (const t of spec.city.topperStyles) allUsedToppers.add(t)
  }
  assert.equal(allUsedToppers.size, TOPPER_STYLES.length, 'all 12 already-designed building styles must be mounted across the Alien City biomes')

  // Verify every style building topper builds cleanly with feet near y=0
  const track = []
  const dummyMat = new THREE.MeshBasicMaterial()
  const mats = {wall: dummyMat, trim: dummyMat, accent: dummyMat, glow: dummyMat}
  for (const style of TOPPER_STYLES) {
    const built = buildStyleBuildingTopper(THREE, style, mats, g => { track.push(g); return g })
    assert.ok(built.group.children.length > 0 && built.baseW > 0 && built.baseD > 0)
  }
  for (const g of track) g.dispose()
  dummyMat.dispose()

  // Verify BiomeLayer mounts toppers flush on real City skyscrapers & preserves classic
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
  assert.ok(towers.length >= 12, `expected real City skyscrapers, got ${towers.length}`)
  const mockWorld = {
    group: new THREE.Group(),
    ground: groundOf(0),
    getCitySkyscrapers: () => towers,
    setBiomeColors: () => {},
    pieces: {state: new Uint8Array(towers.length)},
  }
  const layer = createBiomeLayer({THREE, parentGroup: mockWorld.group, arenaWorld: mockWorld, lean: false})
  const classicRes = layer.applyBiome('classic')
  assert.equal(classicRes.toppers, 0, 'classic biome stays intact with 0 alien toppers')

  for (const alienId of ['xenon_crystal', 'crimson_mycelia', 'aether_reef', 'obsidian_volt']) {
    const res = layer.applyBiome(alienId)
    assert.equal(res.toppers, towers.length, `${alienId} must top every City skyscraper shaft`)
    assert.ok(res.props >= 12, `${alienId} must populate alien wilderness flora`)
    for (const item of layer.mountedToppers) {
      assert.ok(Math.abs(item.group.position.y - (item.tower.topY - 0.08)) < 0.01, 'topper pivot must snap flush onto tower shaft top')
    }
  }
  layer.dispose()
  disposeMyr5ShadingCache()
})

test('Offline integrity: zero external URLs or fetch() calls across all Phase 1-3 sandbox modules', () => {
  const files = [
    '../src/world/sandbox/myr5-shading.js',
    '../src/world/sandbox/coach-npcs.js',
    '../src/world/sandbox/retro-npcs.js',
    '../src/world/sandbox/god-citizens.js',
    '../src/world/sandbox/biome-specs.js',
    '../src/world/sandbox/skyscraper-toppers.js',
  ]
  for (const rel of files) {
    const src = readFileSync(join(import.meta.dirname, rel), 'utf8')
    assert.equal(/https?:\/\//i.test(src), false, `external URL in ${rel}`)
    assert.equal(/\bfetch\s*\(/i.test(src), false, `fetch() in ${rel}`)
  }
})
