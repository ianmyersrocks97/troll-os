import test from 'node:test'
import assert from 'node:assert/strict'
import {join} from 'node:path'
import {pathToFileURL} from 'node:url'
import {createClothSim, createClothSystem} from '../src/world/sandbox/cloth.js'
import {resolveMaterial} from '../../scaffold/interface/genesis/arena/ascii/semantic.mjs'

const threePath = join(process.env.CITY_ROOT || 'D:/hive-work/city-pin-b42edd3', 'node_modules/three/build/three.module.js')
const THREE = await import(pathToFileURL(threePath).href)

const hung = () => {
  const s = createClothSim({cols: 11, rows: 15, width: 1.4, height: 3})
  for (let x = 0; x < 11; x++) s.pins.set([x / 10 * 1.1, 4, Math.sin(x * 1.5) * .04], x * 3)
  s.settle(); for (let i = 0; i < 240; i++) s.step([0, 0, 0], [])
  return s
}
const hem = (s, a) => { let v = 0; for (let x = 0; x < s.cols; x++) v += s.p[((s.rows - 1) * s.cols + x) * 3 + a]; return v / s.cols }

test('cloth hangs without stretching, a blow swings it out and it comes back', () => {
  const s = hung(), y = hem(s, 1), z = hem(s, 2)
  assert.ok(Math.abs(4 - y - 3) < .3, 'hem at ' + y)
  for (let i = 0; i < 12; i++) { s.impulse(.55, 2, -.6, 3, 9); s.step([0, 0, 0], []) }
  let far = 0
  for (let i = 0; i < 60; i++) { s.step([0, 0, 0], []); far = Math.max(far, Math.abs(hem(s, 2) - z)) }
  assert.ok(far > .4, 'swung ' + far)
  for (let i = 0; i < 1500; i++) s.step([0, 0, 0], [])
  assert.ok(Math.abs(hem(s, 2) - z) < .12)
  assert.ok(s.p.every(Number.isFinite))
})
test('no blow, however hard, throws a cape flat', () => {
  const s = createClothSim({cols: 9, rows: 11, width: .8, height: .95}), top = 3
  for (let x = 0; x < 9; x++) s.pins.set([x / 8 * .5, top, 0], x * 3)
  s.settle(); for (let i = 0; i < 120; i++) s.step([0, 0, 0], [])
  for (let i = 0; i < 6; i++) { s.impulse(.25, 2.4, -.8, 4, 60); s.step([0, 0, 0], []) }
  let high = 0, out = 0
  for (let i = 0; i < 90; i++) { s.step([0, 0, 0], []); high = Math.max(high, hem(s, 1)); out = Math.max(out, Math.abs(hem(s, 2))) }
  assert.ok(out > .35 && high < top - .15, `out ${out} high ${high}`)
})
test('nobody stands inside the cloth and a respawn does not tear it across the city', () => {
  const s = hung(), body = {x: .55, y: 2.2, z: .1, r: .5}
  for (let i = 0; i < 90; i++) s.step([0, 0, 0], [body])
  for (let i = s.cols * 3; i < s.p.length; i += 3) assert.ok(Math.hypot(s.p[i] - body.x, s.p[i + 1] - body.y, s.p[i + 2] - body.z) > body.r * .97)
  for (let x = 0; x < s.cols; x++) s.pins[x * 3] += 80
  s.step([0, 0, 0], [])
  assert.ok(hem(s, 0) > 79)
})
test('a banner is normally lit with stable woven UVs and a shared canvas profile', () => {
  const scene = new THREE.Scene(), cloth = createClothSystem({THREE, scene, lean: true})
  const {mesh} = cloth.addBanner({x: 1, y: 4, z: 2})
  const eye = new THREE.Vector3(1, 2, -3)
  cloth.update(.03, eye)
  assert.equal(mesh.material.isMeshLambertMaterial, true)
  assert.equal(mesh.material.map, null)
  assert.equal(mesh.material.uniforms, undefined)
  assert.equal(resolveMaterial(mesh), 150)
  assert.equal(mesh.userData.semanticUV, true)
  const uv = mesh.geometry.attributes.uv.array.slice()
  const vertices = mesh.geometry.attributes.position.array.slice()
  cloth.impulse(new THREE.Vector3(1, 2, 1))
  for (let i = 0; i < 10; i++) cloth.update(.03, eye)
  assert.deepEqual(mesh.geometry.attributes.uv.array, uv)
  assert.notDeepEqual(mesh.geometry.attributes.position.array, vertices)
  cloth.dispose()
  assert.equal(scene.children.length, 0)
})
