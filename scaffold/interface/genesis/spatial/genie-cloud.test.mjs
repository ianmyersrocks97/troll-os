import test from 'node:test'
import assert from 'node:assert/strict'
import {dirname, join} from 'node:path'
import {pathToFileURL} from 'node:url'
import {cityRequire} from '../../grid05a/build.mjs'
import {CLOUD_POOL, cloudPieces, createGenieCloud} from './genie-cloud.mjs'
import {LIFE_MS, stepBreathe} from './actor-clock.mjs'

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

  // B2 regression check: fading breathe 1 -> 0 over 1.5 s after 5 min awake must not rewind.
  let prev = cloudPieces({t: 300, breathe: 1})
  let maxStep = 0
  for (let frame = 1; frame <= 36; frame++) {
    const dt = frame / 24
    const cur = cloudPieces({t: 300 + dt, breathe: Math.max(0, 1 - dt / 1.5)})
    for (let i = 0; i < cur.length; i++) {
      maxStep = Math.max(maxStep, Math.hypot(cur[i][0] - prev[i][0], cur[i][1] - prev[i][1], cur[i][2] - prev[i][2]))
    }
    prev = cur
  }
  assert.ok(maxStep < 0.06, `expected smooth Genie cloud fade (<0.06/frame), got ${maxStep}`)

  // B4 regression check: sleep-to-wake (t=0) and mid-fade re-wake must not jump on the first frame.
  let level = 0
  const born = 50_000, awake = born + LIFE_MS
  prev = cloudPieces({t: 0, breathe: 0})
  let maxWakeStep = 0
  for (let frame = 0; frame <= 24; frame++) {
    const now = born + frame * (1000 / 24)
    level = stepBreathe({level, now, born, awake, dtMs: frame === 0 ? 0 : 1000 / 24})
    const cur = cloudPieces({t: (now - born) / 1000, breathe: level})
    for (let i = 0; i < cur.length; i++) {
      maxWakeStep = Math.max(maxWakeStep, Math.hypot(cur[i][0] - prev[i][0], cur[i][1] - prev[i][1], cur[i][2] - prev[i][2]))
    }
    prev = cur
  }
  assert.ok(maxWakeStep < 0.05, `expected smooth Genie cloud wake (<0.05/frame), got ${maxWakeStep}`)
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
