import test from 'node:test'
import assert from 'node:assert/strict'
import {registerHooks} from 'node:module'
import {join} from 'node:path'
import {pathToFileURL} from 'node:url'

// The builds give this name to the pinned engine; so does this test.
const three = pathToFileURL(join(process.env.CITY_ROOT || 'D:/hive-work/city-pin-b42edd3', 'node_modules/three/build/three.module.js')).href
registerHooks({resolve: (name, context, next) => name === 'spatial-three' ? {url: three, shortCircuit: true} : next(name, context)})
const THREE = await import(three), {createWorld} = await import('./world.mjs'), {INK_BLEND} = await import('./ink.mjs')

test('ink: whatever breaks a block, the block is announced once, comes apart, and is whole again where it lies', () => {
  const world = createWorld({lean: true, shared: {uTime: {value: 0}, uDomain: {value: 0}, uDomainColor: {value: new THREE.Color()}}})
  let loose; world.group.traverse(o => { loose ??= o.geometry?.attributes.loose?.array })
  const any = () => loose.some(v => v > 0)
  world.update(1 / 60, {x: 0, z: 0})
  assert.equal(world.broken.length, 0); assert.equal(any(), false)
  const y = world.ground(0, 0)
  world.raise(Array.from({length: 12}, (_, j) => ({x: 0, y: y + j % 4 + .5, z: j >> 2, w: 1, h: 1, d: 1, yaw: 0, base: j % 4 === 0, key: [0, j % 4, j >> 2], kind: 0, tint: '#a08070'})))
  for (let i = 0; i < 120; i++) world.update(1 / 60, {x: 0, z: 0})
  assert.equal(world.broken.length, 0)
  const broke = world.pieces.blast(0, y + 1, 1, 4, 14)
  assert.ok(broke > 0)
  for (let i = 0; i < 6; i++) world.update(1 / 60, {x: 0, z: 0})
  assert.ok(world.broken.length >= broke); assert.equal(new Set(world.broken).size, world.broken.length); assert.ok(any())
  assert.ok(world.tintOf(world.broken[0]).isColor)
  for (let i = 0; i < 3000 && (world.pieces.moving.size || any()); i++) world.update(1 / 30, {x: 0, z: 0})
  assert.equal(any(), false)
})

test('ink: the brightest symbol wins, light never adds up to white', () => assert.equal(INK_BLEND.blendEquation, THREE.MaxEquation))
