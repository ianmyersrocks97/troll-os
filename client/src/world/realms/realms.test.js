// node --test client/src/world/realms/realms.test.js   (CITY_ROOT as for the build)
import test from 'node:test'
import assert from 'node:assert/strict'
import {createHash} from 'node:crypto'
import {dirname, join} from 'node:path'
import {pathToFileURL} from 'node:url'
import {cityRequire} from '../../../../scaffold/interface/grid05a/build.mjs'
import {GODS} from '../../../../scaffold/interface/genesis/arena/roster.mjs'
import {CLEAR, COUNTRIES, GATE, createScenery} from './index.js'

const THREE = await import(pathToFileURL(join(dirname(cityRequire.resolve('three')), 'three.module.js')))

test('every god has a realm of his own: outside the slabs, open at the front, within budget, thrown away wholly', () => {
  assert.deepEqual(Object.keys(COUNTRIES).sort(), [...GODS].sort())
  const seen = new Set()
  for (const god of GODS) {
    const count = {}
    for (const lean of [false, true]) {
      const scenery = createScenery(THREE, god, {lean}), host = new THREE.Scene(), parts = [...scenery.root.children], hash = createHash('sha256'), gone = {geometry: 0, material: 0}
      host.add(scenery.root); count[lean] = 0
      for (const mesh of parts) {
        const {position, color} = mesh.geometry.attributes, index = mesh.geometry.index, [a, b, c] = [0, 1, 2].map(() => new THREE.Vector3())
        count[lean] += index.count / 3; hash.update(Buffer.from(position.array.buffer)).update(Buffer.from(color.array.buffer)); assert.ok(position.array.every(Number.isFinite), god)
        for (let i = 0; i < index.count; i += 3) {
          [a, b, c].forEach((v, k) => v.fromBufferAttribute(position, index.getX(i + k)))
          // Points along the edges too: a long face may pass nearer than its corners.
          for (const [p, q] of [[a, b], [b, c], [c, a]]) for (const t of [0, .25, .5, .75]) {
            const x = p.x + (q.x - p.x) * t, y = p.y + (q.y - p.y) * t, z = p.z + (q.z - p.z) * t
            assert.ok(Math.hypot(x, z) > CLEAR, `${god}: ${[x, y, z]} stands among the slabs`)
            assert.ok(y < .4 || Math.abs(Math.atan2(x, z)) > GATE - .1, `${god}: ${[x, y, z]} stands in the gate`)
          }
        }
        for (const what of ['geometry', 'material']) mesh[what].addEventListener('dispose', () => gone[what]++)
      }
      assert.ok(count[lean] <= 120_000, `${god}: ${count[lean]} triangles`); seen.add(hash.digest('hex'))
      scenery.dispose(); scenery.dispose()
      assert.deepEqual(gone, {geometry: parts.length, material: parts.length}); assert.equal(host.children.length, 0); assert.equal(scenery.root.children.length, 0)
    }
    assert.ok(count.true < count.false, `${god}: lean ${count.true} of ${count.false}`)
  }
  assert.equal(seen.size, 48)
})
