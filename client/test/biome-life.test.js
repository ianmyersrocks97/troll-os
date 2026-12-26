import test from 'node:test'
import assert from 'node:assert/strict'
import {createHash} from 'node:crypto'
import {readFileSync} from 'node:fs'
import {join} from 'node:path'
import {pathToFileURL} from 'node:url'
import {AD_TEXT, BIOME_LIFE} from '../src/world/sandbox/biome-life.js'
import {BIOME_ORDER} from '../src/world/sandbox/biome-specs.js'
import {MONSTER_ARCHETYPES, WANTED_TIERS, createGtaMonsters, poolFor} from '../src/world/sandbox/gta-monsters.js'
import {AD_SECONDS, adAt, createBillboards} from '../src/world/sandbox/billboards.js'
import {createCoaches, coachLegs} from '../src/world/sandbox/coaches.js'
import {BIOME_SPECS} from '../src/world/sandbox/biome-specs.js'
import {GODS} from '../../scaffold/interface/genesis/arena/roster.mjs'
import {TITANS} from '../../scaffold/interface/genesis/arena/clips.mjs'
import life from '../src/world/sandbox/life-lock.json' with {type: 'json'}
import walkers from '../src/world/sandbox/walker-lock.json' with {type: 'json'}
import homeRoom from '../../scaffold/interface/genesis/spatial/pack-lock.json' with {type: 'json'}

const THREE = await import(pathToFileURL(join(process.env.CITY_ROOT || 'D:/hive-work/city-pin-b42edd3', 'node_modules/three/build/three.module.js')).href)

test('seven biomes, and nothing lives in two of them', () => {
  assert.deepEqual(Object.keys(BIOME_LIFE), [...BIOME_ORDER]); assert.equal(BIOME_ORDER.length, 7)
  for (const what of ['ads', 'gods', 'herds', 'coaches']) { const all = Object.values(BIOME_LIFE).flatMap(l => l[what]); assert.equal(new Set(all).size, all.length, what + ' shared by two biomes') }
  const ads = Object.values(BIOME_LIFE).flatMap(l => l.ads)
  assert.deepEqual([...ads].sort(), Object.keys(AD_TEXT).sort()); assert.deepEqual([...ads].sort(), Object.keys(life.ads).sort())
  const bodies = [...GODS, ...Object.values(walkers.packs).map(p => p.god)]
  for (const [id, l] of Object.entries(BIOME_LIFE)) {
    assert.ok(l.gods.every(g => bodies.includes(g)), id); assert.ok(l.herds.every(c => coachLegs(c) === 4), id + ' herd must have four legs')
    for (const c of [...l.herds, ...l.coaches]) assert.ok(life.bodies['coach-' + c], c)
    // A god walks only in the city that shows his advert: everybody advertised there who has a body, and nobody else.
    assert.deepEqual([...l.gods].sort(), l.ads.filter(a => bodies.includes(a)).sort(), id); assert.ok(l.gods.length, id)
  }
})
test('a god who only walks has a checked lean pack, and no seat in the tree or the Home Room', () => {
  for (const [file, pin] of Object.entries(walkers.packs)) {
    const bytes = readFileSync(new URL('../src/world/sandbox/walkers/' + file, import.meta.url)), json = JSON.parse(bytes.subarray(20, 20 + bytes.readUInt32LE(12))), root = json.nodes[json.scenes[0].nodes[0]].extras
    assert.equal(file, pin.god + '-lean.glb'); assert.equal(bytes.length, pin.bytes); assert.equal(createHash('sha256').update(bytes).digest('hex'), pin.sha256); assert.equal(pin.quality, 'lean')
    assert.equal(root.pantheon_id, pin.god); assert.equal(root.pantheon_role, null); assert.ok(json.animations.some(a => a.name === 'WALK'))
    assert.ok(!GODS.includes(pin.god) && !homeRoom.packs[file], pin.god); assert.equal(Object.values(BIOME_LIFE).filter(l => l.gods.includes(pin.god) && l.ads.includes(pin.god)).length, 1)
  }
})
test('every biome has its own people, beasts, monsters and one kaiju', () => {
  for (const biome of BIOME_ORDER) {
    const own = Object.entries(MONSTER_ARCHETYPES).filter(([, a]) => a.biome === biome), count = kind => own.filter(([, a]) => a.kind === kind).length
    for (const kind of ['person', 'beast', 'monster']) assert.ok(count(kind) >= 1, `${biome} ${kind}`)
    assert.equal(count('kaiju'), 1, biome)
    for (const tier of WANTED_TIERS.slice(1)) assert.ok(poolFor(tier, biome).length, `${biome} ${tier.stars}`)
  }
  for (const id of Object.keys(MONSTER_ARCHETYPES)) assert.ok(TITANS[id] || life.bodies['foe-' + id], id)
  const mobs = createGtaMonsters({THREE, scene: new THREE.Scene(), ground: () => 0}), eye = new THREE.Vector3()
  mobs.setBiome('red_desert'); mobs.addHeat(95, 'test', eye); for (let i = 0; i < 40; i++) mobs.update(.25, eye)
  assert.ok(mobs.active.length > 3); assert.ok(mobs.active.every(m => m.arch.biome === 'red_desert')); assert.ok(mobs.active.some(m => m.kind === 'leviathan'))
  mobs.setBiome('aether_reef'); for (let i = 0; i < 8; i++) mobs.update(.25, eye)
  assert.ok(mobs.active.every(m => m.arch.biome === 'aether_reef')); mobs.dispose()
})
test('an advert plays its three frames, then its words, then makes room for the next', () => {
  const seen = []; for (let t = 0; t < AD_SECONDS * 2; t += .05) { const {ad, frame} = adAt(t, 2), k = ad + ':' + frame; if (seen.at(-1) !== k) seen.push(k) }
  assert.deepEqual(seen, [0, 1].flatMap(a => [0, 1, 2, 0, 1, 2, 0, 1, 2, 3].map(f => a + ':' + f)))
  const state = new Uint8Array(4), tower = {cx: -94, cz: -23, w: 13, d: 13, topY: 15, sampleIdx: 2}
  const boards = createBillboards({THREE, parentGroup: new THREE.Group(), arenaWorld: {ground: () => 0, getCitySkyscrapers: () => [tower], pieces: {state}}})
  boards.setBiome('ember_forge'); assert.deepEqual(boards.names, ['hephaestus', 'vulcan', 'hestia'])
  boards.update(.1, {x: -60, y: 2, z: 0}); assert.ok(boards.screens.every(s => s.group.visible)); assert.equal(boards.screens.filter(s => s.big).length, 2)
  state[2] = 1; boards.update(.1, {x: -60, y: 2, z: 0}); assert.ok(boards.screens.every(s => s.group.visible === !s.tower), 'a screen falls with its building'); boards.dispose()
})
test('coaches train, run from a blow and get up again', () => {
  const coaches = createCoaches({THREE, scene: new THREE.Scene(), ground: () => 0, makeMaterial: () => null}); coaches.setBiome(BIOME_SPECS.obsidian_volt)
  assert.ok(coaches.agents.some(a => a.id === 'hound' && a.legs === 4)); const a = coaches.agents[0], origin = new THREE.Vector3(a.x, 1.6, a.z + 2), ahead = new THREE.Vector3(0, 0, -1)
  assert.ok(coaches.hasTargetNear(origin, ahead)); assert.ok(coaches.punch(origin, ahead).hit)
  const from = Math.hypot(a.x - origin.x, a.z - origin.z); for (let i = 0; i < 40; i++) coaches.update(.05, origin); assert.ok(Math.hypot(a.x - origin.x, a.z - origin.z) > from + 3)
  assert.ok(coaches.blast({x: a.x, z: a.z}, 5, 10).hits); a.hp = 0; a.state = 'down'; a.t = 0; for (let i = 0; i < 160; i++) coaches.update(.05, {x: 500, z: 500}); assert.notEqual(a.state, 'down'); assert.equal(a.hp, 4)
  const stood = coaches.agents.map(c => c.start.join()); for (let i = 0; i < 2; i++) coaches.blast({x: a.x, z: a.z}, 500, 10); for (let i = 0; i < 20; i++) coaches.update(.05, origin); assert.ok(coaches.agents.every(c => c.state === 'down'))
  coaches.reset(); assert.ok(coaches.agents.every((c, i) => c.state === 'train' && c.hp === 4 && [c.x, c.z].join() === stood[i])); coaches.dispose()
})
