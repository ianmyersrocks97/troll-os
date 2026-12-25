import test from 'node:test'
import assert from 'node:assert/strict'
import {dirname, join} from 'node:path'
import {pathToFileURL} from 'node:url'
import {cityRequire} from '../../grid05a/build.mjs'
import {
  ROOM_CONTRACT_VERSION,
  ROOM_LIGHT_COUNTS,
  ROOM_MAX_TRIANGLES,
  defaultZones,
  extractLights,
  normalizeRoom,
  resolveGodRoom,
  validateRoom,
} from './room-contract.mjs'
import {GOD_ROOMS} from './god-rooms/index.mjs'

const threeModule = join(dirname(cityRequire.resolve('three')), 'three.module.js')
const THREE = await import(pathToFileURL(threeModule))

test('default fallback room conforms to Room Contract v1', () => {
  assert.equal(Object.keys(GOD_ROOMS).length, 24)
  const room = resolveGodRoom(THREE, {god: 'poseidon', lean: false}, {registry: {}})
  try {
    const check = validateRoom(THREE, room)
    assert.equal(check.ok, true, check.errors.join('; '))
    assert.equal(room.version, ROOM_CONTRACT_VERSION)
    assert.ok(room.zones.book.isBox3 && room.zones.prop.isBox3 && room.zones.tree.isBox3)
    assert.ok(room.lights.key?.isDirectionalLight)
    assert.ok(room.lights.fill?.isDirectionalLight)
    assert.ok(room.lights.rim?.isPointLight)
    assert.ok(Number.isFinite(room.lights.key.userData.baseIntensity))
    const {counts} = extractLights(room.root)
    assert.deepEqual(counts, ROOM_LIGHT_COUNTS)
  } finally {
    room.dispose()
    // Dispose must be idempotent.
    room.dispose()
  }
})

test('resolveGodRoom uses a valid custom god room and falls back safely on invalid ones', () => {
  let customDisposed = 0
  const makeValidCustom = (T) => {
    const root = new T.Group()
    root.add(
      new T.HemisphereLight(0xffffff, 0x221133, 1),
      new T.DirectionalLight(0xffddaa, 2),
      new T.DirectionalLight(0x99aaff, 1),
      new T.DirectionalLight(0xaa88ff, 1.2),
      new T.PointLight(0xffbb77, 4, 4),
      new T.PointLight(0xffe0bb, 10, 4),
      new T.PointLight(0xbfa1ff, 8, 4),
    )
    const mesh = new T.Mesh(new T.BoxGeometry(1, 1, 1), new T.MeshStandardMaterial())
    root.add(mesh)
    return {
      version: 1,
      root,
      pedestal: [3.11, 1.36, 0.43],
      anchors: {
        tree: new T.Vector3(0.74, 3.12, 0.37),
        book: new T.Vector3(0.1, 1.43, 1.1),
        prop: new T.Vector3(3.11, 2.2, 0.43),
      },
      zones: defaultZones(T),
      dispose() {
        customDisposed++
        mesh.geometry.dispose()
        mesh.material.dispose()
      },
    }
  }
  const okRoom = resolveGodRoom(THREE, {god: 'zeus'}, {registry: {zeus: makeValidCustom}})
  assert.equal(validateRoom(THREE, okRoom).ok, true)
  okRoom.dispose()
  okRoom.dispose()
  assert.equal(customDisposed, 1)

  // Invalid custom room (wrong light counts) must be disposed and fall back cleanly.
  let badDisposed = 0
  const makeBadCustom = (T) => ({
    root: new T.Group(),
    pedestal: [3.11, 1.36, 0.43],
    anchors: {tree: new T.Vector3(), book: new T.Vector3(), prop: new T.Vector3()},
    dispose() { badDisposed++ },
  })
  const fallbackRoom = resolveGodRoom(THREE, {god: 'zeus'}, {registry: {zeus: makeBadCustom}})
  assert.equal(badDisposed, 1)
  assert.equal(validateRoom(THREE, fallbackRoom).ok, true)
  assert.equal(fallbackRoom.root.name, 'Twilight rotunda')
  fallbackRoom.dispose()
})

test('validateRoom rejects missing Vector3 anchors, wrong version, and over-budget InstancedMesh geometry', () => {
  const room = normalizeRoom(THREE, {
    root: new THREE.Group(),
    pedestal: [0, 1.36, 0],
    anchors: {tree: [0, 0, 0], book: new THREE.Vector3(), prop: new THREE.Vector3()},
    dispose() {},
  })
  const check = validateRoom(THREE, room, {maxTriangles: ROOM_MAX_TRIANGLES})
  assert.equal(check.ok, false)
  assert.ok(check.errors.some(e => e.includes('anchors.tree')))
  assert.ok(check.errors.some(e => e.includes('hemisphere')))

  // B3: version mismatch must NOT be overwritten before validation.
  const makeShell = (version = 1) => {
    const root = new THREE.Group()
    root.add(
      new THREE.HemisphereLight(0xffffff, 0x221133, 1),
      new THREE.DirectionalLight(0xffddaa, 2),
      new THREE.DirectionalLight(0x99aaff, 1),
      new THREE.DirectionalLight(0xaa88ff, 1.2),
      new THREE.PointLight(0xffbb77, 4, 4),
      new THREE.PointLight(0xffe0bb, 10, 4),
      new THREE.PointLight(0xbfa1ff, 8, 4),
    )
    return {
      version,
      root,
      pedestal: [3.11, 1.36, 0.43],
      anchors: {
        tree: new THREE.Vector3(0.74, 3.12, 0.37),
        book: new THREE.Vector3(0.1, 1.43, 1.1),
        prop: new THREE.Vector3(3.11, 2.2, 0.43),
      },
      zones: defaultZones(THREE),
      dispose() {},
    }
  }
  const wrongVer = normalizeRoom(THREE, makeShell(99))
  assert.equal(wrongVer.version, 99)
  const verCheck = validateRoom(THREE, wrongVer)
  assert.equal(verCheck.ok, false)
  assert.ok(verCheck.errors.some(e => e.includes('version')))
  const fallbackVer = resolveGodRoom(THREE, {god: 'zeus'}, {registry: {zeus: () => makeShell(99)}})
  assert.equal(fallbackVer.root.name, 'Twilight rotunda')
  fallbackVer.dispose()

  // B3: InstancedMesh triangles must be multiplied by instance count.
  const heavy = makeShell(1)
  const boxGeo = new THREE.BoxGeometry(1, 1, 1) // 12 triangles per instance
  const boxMat = new THREE.MeshStandardMaterial()
  const inst = new THREE.InstancedMesh(boxGeo, boxMat, 100_000) // 1,200,000 triangles
  heavy.root.add(inst)
  const heavyNorm = normalizeRoom(THREE, heavy)
  const heavyCheck = validateRoom(THREE, heavyNorm, {maxTriangles: ROOM_MAX_TRIANGLES})
  assert.equal(heavyCheck.ok, false)
  assert.ok(heavyCheck.errors.some(e => e.includes('triangle count')))
  boxGeo.dispose()
  boxMat.dispose()
})
