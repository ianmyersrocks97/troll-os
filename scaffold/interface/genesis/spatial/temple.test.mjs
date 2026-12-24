import test from 'node:test'
import assert from 'node:assert/strict'
import {createHash} from 'node:crypto'
import {dirname, join} from 'node:path'
import {pathToFileURL} from 'node:url'
import {cityRequire} from '../../grid05a/build.mjs'
import {createTemple} from './temple.mjs'
import {GUIDES} from './boards.mjs'

const threeModule = join(dirname(cityRequire.resolve('three')), 'three.module.js')
const THREE = await import(pathToFileURL(threeModule))
const gods = ['poseidon', 'daedalus', 'hermes', 'athena', 'hephaestus', 'apollo', 'hera', 'loki']

function readMeshes(root) {
  const meshes = []
  root.traverse(object => {
    if (object.isMesh) meshes.push(object)
  })
  return meshes
}

function triangles(meshes) {
  return meshes.reduce((sum, mesh) => sum + mesh.geometry.index.count / 3, 0)
}

test('the eight guides have distinct 3D relics with the same room and book framing', () => {
  const camera = new THREE.PerspectiveCamera(30, 16 / 9, 0.1, 100)
  camera.position.set(0, 3.5, 10.5)
  camera.lookAt(0, 2.8, 0)
  camera.updateMatrixWorld()
  const signatures = new Set()
  const names = new Set()
  for (const god of gods) {
    const scene = createTemple(THREE, {god})
    try {
      assert.deepEqual(scene.anchors.tree.toArray(), [0.74, 3.12, 0.37])
      assert.deepEqual(scene.anchors.book.toArray(), [0.10, 1.43, 1.10])
      for (const anchor of Object.values(scene.anchors)) {
        assert.ok(anchor.isVector3)
        assert.ok(anchor.clone().project(camera).toArray().every(value => Math.abs(value) < 1))
      }
      assert.ok(scene.anchors.prop.x > 2.8)
      const hash = createHash('sha256')
      for (const mesh of readMeshes(scene.root)) {
        const positions = mesh.geometry.getAttribute('position')
        assert.ok(positions.array.every(Number.isFinite))
        hash.update(Buffer.from(positions.array.buffer))
      }
      signatures.add(hash.digest('hex'))
      names.add(scene.root.userData.relic)
      assert.equal(GUIDES.find(g => g.id === god).carries, scene.root.userData.relic, 'the label names what stands there')
    } finally {
      scene.dispose()
    }
  }
  assert.equal(signatures.size, gods.length)
  assert.equal(names.size, gods.length)
})

test('a guide without a carved relic gets an empty pedestal to stand the real item on', () => {
  const carved = createTemple(THREE, {god: 'loki'}), empty = createTemple(THREE, {god: 'genie'})
  try {
    assert.equal(empty.root.userData.relic, null)
    assert.deepEqual(empty.pedestal, carved.pedestal)
    assert.ok(triangles(readMeshes(empty.root)) < triangles(readMeshes(carved.root)))
  } finally {
    carved.dispose()
    empty.dispose()
  }
})

test('lean room keeps anchors and reduces geometry with the same five surface batches', () => {
  const full = createTemple(THREE)
  const lean = createTemple(THREE, {lean: true})
  try {
    assert.deepEqual(full.anchors, lean.anchors)
    const meshes = readMeshes(full.root)
    const leanMeshes = readMeshes(lean.root)
    assert.equal(meshes.length, 5)
    assert.equal(leanMeshes.length, meshes.length)
    assert.ok(triangles(meshes) < 80000)
    assert.ok(triangles(leanMeshes) < triangles(meshes) * 0.78)
  } finally {
    full.dispose()
    lean.dispose()
  }
})

test('the room disposes owned GPU resources exactly once and detaches', () => {
  const temple = createTemple(THREE, {god: 'constructor', lean: true})
  const host = new THREE.Scene()
  host.add(temple.root)
  assert.equal(temple.root.userData.relic, null)
  const meshes = readMeshes(temple.root)
  const counts = {geometry: 0, material: 0}
  for (const mesh of meshes) {
    mesh.material.addEventListener('dispose', () => counts.material++)
    mesh.geometry.addEventListener('dispose', () => counts.geometry++)
  }
  temple.dispose()
  temple.dispose()
  assert.deepEqual(counts, {geometry: meshes.length, material: meshes.length})
  assert.equal(temple.root.children.length, 0)
  assert.equal(host.children.length, 0)
})
