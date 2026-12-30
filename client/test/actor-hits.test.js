import test from 'node:test'
import assert from 'node:assert/strict'
import {registerHooks} from 'node:module'
import {join} from 'node:path'
import {pathToFileURL} from 'node:url'
import {BIOME_SPECS} from '../src/world/sandbox/biome-specs.js'
import {createCityCitizens} from '../src/world/sandbox/city-citizens.js'
import {createCoaches} from '../src/world/sandbox/coaches.js'
import {createGtaMonsters} from '../src/world/sandbox/gta-monsters.js'

const threeURL = pathToFileURL(join(process.env.CITY_ROOT || 'D:/hive-work/city-pin-b42edd3', 'node_modules/three/build/three.module.js')).href
const THREE = await import(threeURL)
const loader = registerHooks({resolve(name, context, next) {
  return next(name === 'spatial-three' ? threeURL : name, context)
}})
const {createFoes} = await import('../src/world/foes.js')
loader.deregister()

const ground = () => 0
const vec = (x, y, z) => new THREE.Vector3(x, y, z)

test('monster hits report after damage and before the defeat callback', () => {
  const events = []
  const monsters = createGtaMonsters({THREE, scene: new THREE.Scene(), ground,
    onMonsterDefeated: monster => events.push(['defeat', monster]),
  })
  const monster = monsters.spawn('werewolf', vec(0, 0, 0))
  const initialHp = monster.hp
  monsters.setGoreHit((actor, killed) => events.push([actor, killed, actor.hp, actor.dying]))

  assert.equal(monsters.strike(monster, 1), false)
  assert.equal(monsters.strike(monster, monster.hp), true)
  assert.equal(monsters.strike(monster, 1), false)
  assert.deepEqual(events, [[monster, false, initialHp - 1, false], [monster, true, 0, true], ['defeat', monster]])
})

test('citizen punches and spell knockouts report the damaged citizen', () => {
  const citizens = createCityCitizens({THREE, scene: new THREE.Scene(), ground})
  const citizen = citizens.agents[0]
  const events = []
  citizens.setGoreHit((actor, ko) => events.push([actor, ko, actor.state]))

  assert.ok(citizens.punch(vec(citizen.x, citizen.y + 1.05, citizen.z + 1), vec(0, 0, -1)).hit)
  assert.equal(citizens.blast(vec(citizen.x, citizen.y, citizen.z), .01, 20).kos, 1)
  assert.deepEqual(events, [[citizen, false, 'stagger'], [citizen, true, 'ko']])
})

test('coach punches and spell knockouts report the damaged coach', () => {
  const coaches = createCoaches({THREE, scene: new THREE.Scene(), ground})
  coaches.setBiome(BIOME_SPECS.classic)
  const coach = coaches.agents[0]
  const events = []
  coaches.setGoreHit((actor, ko) => events.push([actor, ko, actor.state]))

  assert.ok(coaches.punch(vec(coach.x, coach.y + coach.height / 2, coach.z + 1), vec(0, 0, -1)).hit)
  const blast = coaches.blast(vec(coach.x, coach.y, coach.z), .01, 20)
  assert.equal(events.length, 1 + blast.hits)
  assert.deepEqual(events.filter(([actor]) => actor === coach), [[coach, false, 'flee'], [coach, true, 'down']])
})

test('Glitch hits report while the mesh is still attached', () => {
  const scene = new THREE.Scene()
  const events = []
  const foes = createFoes({scene, burst() {}, onBeaten: kind => events.push(kind)})
  foes.haunt([{id: 1, t: 20, state: 'BLOCKED'}])
  const glitch = foes.mobs.get(1)
  glitch.z = 2
  foes.setGoreHit((actor, killed) => {
    assert.equal(actor.mesh.parent, scene)
    events.push([actor, killed, actor.hp])
  })

  for (let hit = 0; hit < 3; hit++) assert.ok(foes.strike(vec(0, 0, 0), vec(0, 0, 1)))
  assert.deepEqual(events, [[glitch, false, 2], [glitch, false, 1], [glitch, true, 0], 'glitch'])
  assert.equal(glitch.mesh.parent, null)
  assert.equal(foes.mobs.size, 0)
})

test('Socket Kraken hits report the boss and its render root before defeat', async () => {
  const titan = {root: new THREE.Group(), blob: new THREE.Group(), now: {}, tall: 12}
  const events = []
  const foes = createFoes({scene: new THREE.Scene(), titans: {summon: async () => titan},
    burst() {}, onBeaten: kind => events.push(kind),
  })
  await foes.summon(vec(32, 0, 14))
  const boss = foes.boss
  const eye = vec(boss.spot.x, boss.spot.y, boss.spot.z - 2)
  foes.setGoreHit((actor, killed) => {
    assert.equal(actor.t.root, titan.root)
    events.push([actor, killed, actor.hp])
  })

  boss.hp = 2
  assert.ok(foes.strike(eye, vec(0, 0, 1)))
  assert.ok(foes.strike(eye, vec(0, 0, 1)))
  assert.equal(foes.strike(eye, vec(0, 0, 1)), false)
  assert.deepEqual(events, [[boss, false, 1], [boss, true, 0], 'boss'])
})
