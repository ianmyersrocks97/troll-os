import test from 'node:test'
import assert from 'node:assert/strict'
import {join} from 'node:path'
import {pathToFileURL} from 'node:url'

import {ZONES} from '../src/world/zones.js'
import {createThemeMaterials} from '../src/world/landmarks.js'
import {
  SANDBOX_PORTAL_POS,
  SANDBOX_PORTAL_RADIUS,
  buildLimbGeo,
  upgradeTreeSkyToCosmos,
  buildCyberTreeArchitecture,
} from '../src/world/cyber-tree.js'

const threePath = join(process.env.CITY_ROOT || 'D:/hive-work/city-pin-b42edd3', 'node_modules/three/build/three.module.js')
const THREE = await import(pathToFileURL(threePath).href)

test('cyber-tree: builds cybernetic-steampunk chassis, deep roots below screen, and central Fun Realm sandbox portal', () => {
  const scene = new THREE.Scene()
  const mats = createThemeMaterials(THREE, 'arcane')
  const uTime = {value: 0}
  const arch = buildCyberTreeArchitecture({THREE, scene, mats, zones: ZONES, uTime, lean: false})

  assert.ok(arch.group.isGroup)
  assert.equal(arch.portalHit.userData.sandbox, true)
  assert.deepEqual([...SANDBOX_PORTAL_POS], [0, 4.3, 2.85])
  assert.ok(SANDBOX_PORTAL_RADIUS >= 1.8)

  // Verify the central portal sits in the open middle trunk without colliding with any zone platform
  for (const z of ZONES) {
    const dist = Math.hypot(z.pos[0] - SANDBOX_PORTAL_POS[0], z.pos[1] - SANDBOX_PORTAL_POS[1], z.pos[2] - SANDBOX_PORTAL_POS[2])
    assert.ok(dist > 4.5, `sandbox portal too close to zone ${z.id} (${dist.toFixed(2)}m)`)
  }

  // Verify deep computer-connected roots extend well below y = -18 (past the bottom of the overview viewport)
  const box = new THREE.Box3().setFromObject(arch.group)
  assert.ok(box.min.y <= -20, `expected deep roots extending below y=-20, got ${box.min.y.toFixed(2)}`)
  assert.ok(arch.group.getObjectByName('cyber-trunk-chassis'))
  assert.ok(arch.group.getObjectByName('computer-root-core'))
  assert.ok(arch.group.getObjectByName('sandbox-fun-realm-portal'))

  // Update & theme swap work cleanly in both live and frozen modes
  arch.setHovered(true)
  arch.update(0.05, 1.0, false)
  arch.setTheme('steampunk')
  arch.update(0.05, 1.5, true)
  arch.setTheme('arcane')
  arch.dispose()
  mats.dispose()
})

test('cyber-tree: rotating cosmic starfield sky preserves skyUniforms and rotates only when unfrozen', () => {
  const scene = new THREE.Scene()
  const skyUniforms = {
    zenith: {value: new THREE.Color('#0c1438')},
    high: {value: new THREE.Color('#2f3d7c')},
    low: {value: new THREE.Color('#9d7ba8')},
    glow: {value: new THREE.Color('#ffcf96')},
    uTime: {value: 0},
    uDomain: {value: 0},
    uDomainColor: {value: new THREE.Color('#9f7bff')},
    uCelestialMode: {value: 1},
  }
  const sky = new THREE.Mesh(new THREE.SphereGeometry(10, 8, 6), new THREE.ShaderMaterial({uniforms: skyUniforms}))
  scene.add(sky)
  const cosmos = upgradeTreeSkyToCosmos({THREE, place: {scene, sky}, uCalm: {value: 1}, lean: true})

  assert.ok(sky.material.fragmentShader.includes('spiralGalaxy'))
  assert.ok(sky.material.fragmentShader.includes('starLayer'))
  assert.ok(sky.material.uniforms.zenith === skyUniforms.zenith)
  const rot0 = cosmos.starField.rotation.y
  cosmos.update(1.0, true)
  assert.equal(cosmos.starField.rotation.y, rot0, 'frozen must not rotate stars')
  cosmos.update(1.0, false)
  assert.ok(cosmos.starField.rotation.y > rot0, 'unfrozen must rotate starfield')
  cosmos.dispose()
  sky.geometry.dispose()
  sky.material.dispose()
})

test('cyber-tree: buildLimbGeo builds valid tapered geometry', () => {
  const path = new THREE.CatmullRomCurve3([new THREE.Vector3(0, 0, 0), new THREE.Vector3(1, 2, 0), new THREE.Vector3(2, 4, 1)])
  const g = buildLimbGeo(THREE, path, 0.8, 0.2, 0.15, 12, 8)
  assert.ok(g.attributes.position.count > 0)
  assert.ok(g.attributes.normal.count === g.attributes.position.count)
  g.dispose()
})
