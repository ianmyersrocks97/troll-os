import test from 'node:test'
import assert from 'node:assert/strict'
import {registerHooks} from 'node:module'
import {join} from 'node:path'
import {pathToFileURL} from 'node:url'
import {resolveMaterial} from './ascii/semantic.mjs'

const threePath = join(process.env.CITY_ROOT || 'D:/hive-work/city-pin-b42edd3', 'node_modules/three/build/three.module.js')
const three = pathToFileURL(threePath).href
const loader = registerHooks({resolve(name, context, next) {
  return next(name === 'spatial-three' ? three : name, context)
}})
const THREE = await import(three)
const {createWorld} = await import('./world.mjs')
const {createSpellFX} = await import('./spell-fx.mjs')
const {createMorph} = await import('./genie-morph.mjs')
loader.deregister()

test('real Arena blocks keep material grain and fracture cutouts without a character texture', () => {
  const shared = {uTime: {value: 0}, uDomain: {value: 0}, uDomainColor: {value: new THREE.Color()}}
  const world = createWorld({lean: true, shared, embed: true})
  world.dawn(0)
  const blocks = world.place.children.find(mesh => mesh.userData.arenaBlocks)
  assert.equal(world.bindInk, undefined)
  assert.ok(blocks.geometry.attributes.loose)
  const shader = {uniforms: {}, vertexShader: '#include <common>\n#include <begin_vertex>',
    fragmentShader: '#include <common>\n#include <color_fragment>\n#include <roughnessmap_fragment>\n#include <emissivemap_fragment>\n#include <opaque_fragment>'}
  blocks.material.onBeforeCompile(shader)
  assert.match(shader.fragmentShader, /grain=vnoise/)
  assert.match(shader.fragmentShader, /totalEmissiveRadiance\+=glowing\*glow/)
  assert.match(shader.fragmentShader, /if\(vLoose>\.01\)crumble/)
  assert.match(shader.fragmentShader, /if\(pick<loose\*\.54 .*\)discard/)
  assert.doesNotMatch(shader.fragmentShader, /sampler2D|inkGlyph|tAtlas|printInk/)
  world.dispose()
})

test('spell energy and morph particles draw from their physical state without an atlas', () => {
  const scene = new THREE.Scene(), time = {value: 0}
  const shared = {uTime: time, uDomain: {value: 0}, uDomainColor: {value: new THREE.Color()}}
  const stage = {scene, shared, lean: true, world: {ground: () => 0}, clock: {time: 0},
    get atlas() { throw Error('Per-mesh atlas sampled') },
    post: {
      size: {value: new THREE.Vector2(900, 600)},
      look: {uFlash: {value: 0}, uSplit: {value: new THREE.Vector4()}},
      get glyphSheet() { throw Error('Per-mesh glyph sheet sampled') },
    }}
  const fx = createSpellFX({stage, hooks: {}})
  const morph = createMorph({stage})
  const sparks = fx.group.children.find(object => object.isPoints)
  fx.spark(new THREE.Vector3(1, 2, 3), new THREE.Vector3(2, 1, 0), '#ff4400')
  stage.clock.time = .05; fx.update(.05, .05)
  assert.equal(sparks.geometry.attributes.position.getY(0), 2)
  assert.equal(sparks.material.uniforms.uTime.value, .05)
  const ball = fx.ball(new THREE.Vector3(), 1, '#33bbff', .5)
  morph.become('orb'); morph.update(.08)
  const dots = morph.root.children.find(object => object.isPoints)
  assert.ok(dots.material.uniforms.k.value > 0 && dots.material.uniforms.k.value < 1)
  for (const effect of [sparks, ball.mesh, dots]) {
    assert.ok(effect.userData.emissiveVfx)
    assert.ok(resolveMaterial(effect, {...effect.material, transparent: false}) >= 0)
    assert.doesNotMatch(effect.material.fragmentShader, /sampler2D|inkGlyph|tAtlas|printInk/)
  }
  fx.dispose(); morph.dispose()
  assert.equal(scene.children.length, 0)
})
