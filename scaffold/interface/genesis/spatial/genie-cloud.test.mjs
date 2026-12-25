import test from 'node:test'
import assert from 'node:assert/strict'
import {dirname, join} from 'node:path'
import {pathToFileURL} from 'node:url'
import {cityRequire} from '../../grid05a/build.mjs'
import {CLOUD_POOL, cloudPieces, createGenieCloud} from './genie-cloud.mjs'

const threeModule = join(dirname(cityRequire.resolve('three')), 'three.module.js')
const THREE = await import(pathToFileURL(threeModule))

test('cloudPieces is deterministic, bounded, and settles to zero motion when breathe=0', () => {
  const a = cloudPieces({t: 1.5, breathe: 1, condense: 0})
  const b = cloudPieces({t: 1.5, breathe: 1, condense: 0})
  assert.deepEqual(a, b)
  assert.ok(a.length <= CLOUD_POOL && a.length > 10)
  // Frozen when breathe === 0 (room sleep invariant).
  assert.deepEqual(cloudPieces({t: 1.0, breathe: 0}), cloudPieces({t: 9.5, breathe: 0}))
  // Lean scales down piece count.
  assert.ok(cloudPieces({t: 1.0, lean: true}).length < a.length)
  // Condense pulls motes inward toward the core.
  const meanR = rows => rows.reduce((s, r) => s + Math.hypot(r[0], r[2]), 0) / rows.length
  assert.ok(meanR(cloudPieces({t: 1.0, condense: 1})) < meanR(cloudPieces({t: 1.0, condense: 0})))
})

test('createGenieCloud uses opaque normal blending, reports outline, and disposes cleanly', () => {
  const cloud = createGenieCloud(THREE, {lean: false})
  assert.equal(cloud.root.visible, false)
  cloud.update({visible: true, t: 1.2, breathe: 1, emotion: 1})
  assert.equal(cloud.root.visible, true)
  const pts = []
  const v = new THREE.Vector3()
  for (const [p, r] of cloud.outline(v)) pts.push([p.x, p.y, p.z, r])
  assert.ok(pts.length > 10)
  assert.ok(pts.flat().every(Number.isFinite))
  // All meshes must use NormalBlending (no additive alpha leaks against night sky).
  cloud.root.traverse(n => {
    if (n.material) assert.equal(n.material.blending, THREE.NormalBlending)
  })
  cloud.update({visible: false})
  assert.equal(cloud.root.visible, false)
  assert.equal([...cloud.outline(v)].length, 0)
  cloud.dispose()
  cloud.dispose()
})
