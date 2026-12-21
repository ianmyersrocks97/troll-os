import test from 'node:test'
import assert from 'node:assert/strict'
import {dirname, join} from 'node:path'
import {pathToFileURL} from 'node:url'
import {cityRequire} from '../../grid05a/build.mjs'
import {createOrrery} from './orrery.mjs'
import {branchLayout} from './navigation.mjs'
import {offlineWorld} from './world.mjs'

const threeModule = join(dirname(cityRequire.resolve('three')), 'three.module.js')
const THREE = await import(pathToFileURL(threeModule))
const camera = new THREE.PerspectiveCamera(30, 1.70, 0.1, 100)
camera.position.set(0, 0, 10.5)
camera.lookAt(0, 0, 0)
camera.updateMatrixWorld()

test('Z0 and every Z1 branch retain their canonical navigation anchors in 3D', () => {
  const world = offlineWorld('plain', 'pantheon')
  for (const branch of [null, ...world.regions]) {
    const nodes = branchLayout(world, branch)
    const orrery = createOrrery(THREE, nodes)
    try {
      assert.deepEqual(Object.keys(orrery.anchors), nodes.map(node => node.id))
      for (const node of nodes) {
        const p = orrery.anchors[node.id].clone().project(camera)
        assert.ok(Math.abs((p.x + 1) * 0.5 - node.point[0]) < 1e-10)
        assert.ok(Math.abs((1 - p.y) * 0.5 - node.point[1]) < 1e-10)
        assert.ok(Math.abs(p.z) < 1)
      }
      const bounds = new THREE.Box3().setFromObject(orrery.root)
      assert.ok(bounds.min.z < -0.3 && bounds.max.z > 0.5)
      assert.ok(orrery.root.children.every(object => object.isMesh))
      assert.ok(orrery.root.children.length <= 7)
      const triangles = orrery.root.children.reduce((sum, mesh) =>
        sum + (mesh.geometry.index?.count ?? mesh.geometry.attributes.position.count) / 3 *
        (mesh.isInstancedMesh ? mesh.count : 1), 0)
      assert.ok(triangles < 25000)
    } finally {
      orrery.dispose()
    }
  }
})

test('theme changes and pruning preserve anchors through repeated creation and disposal', () => {
  const fullWorld = offlineWorld('plain', 'pantheon')
  const base = createOrrery(THREE, branchLayout(fullWorld))
  const changed = createOrrery(THREE, branchLayout(offlineWorld('starship', 'butler')))
  const host = new THREE.Scene()
  host.add(base.root, changed.root)
  const geometry = base.root.children[0].geometry
  let disposed = 0
  geometry.addEventListener('dispose', () => disposed++)
  assert.deepEqual(changed.anchors, base.anchors)
  base.dispose()
  base.dispose()
  assert.equal(disposed, 1)
  assert.deepEqual(host.children, [changed.root])
  assert.ok(changed.root.children.every(mesh => mesh.geometry !== geometry))
  changed.dispose()
  assert.equal(host.children.length, 0)
})

test('every child destination adds a satellite without moving its parent', () => {
  const world = offlineWorld('plain', 'pantheon')
  const [workshop] = branchLayout(world, 'center').filter(node => node.id === 'slot:place:P04')
  const full = createOrrery(THREE, [workshop])
  const bare = createOrrery(THREE, [{...workshop, slots: []}])
  try {
    // 3 seats + 5 domains: the layout's children, past the ring cap of 6 on a second ring.
    assert.equal(workshop.slots.length, 8)
    assert.deepEqual(full.anchors, bare.anchors)
    const count = orrery => orrery.root.children.find(object => object.isInstancedMesh).count
    assert.equal(count(full), count(bare) + workshop.slots.length)
  } finally {
    full.dispose()
    bare.dispose()
  }
})

test('a fan below 1 pulls the satellites toward their node and fan 1 changes nothing', () => {
  const [p04] = branchLayout(offlineWorld('plain', 'pantheon'), 'center').filter(n => n.id === 'slot:place:P04')
  const tips = node => {
    const orrery = createOrrery(THREE, [node])
    try {
      const gems = orrery.root.children.find(object => object.isInstancedMesh)
      const m = new THREE.Matrix4(), v = new THREE.Vector3()
      return Array.from({length: node.slots.length}, (_, i) => {
        gems.getMatrixAt(gems.count - node.slots.length + i, m)
        return v.setFromMatrixPosition(m).distanceTo(orrery.anchors[node.id])
      })
    } finally { orrery.dispose() }
  }
  const base = tips({...p04, fan: undefined}), one = tips({...p04, fan: 1}), tight = tips({...p04, fan: .55})
  assert.deepEqual(one, base)
  tight.forEach((d, i) => assert.ok(d < base[i], `slot ${i}`))
  assert.ok(tight.every(d => d > .3), 'still outside the node')
})

