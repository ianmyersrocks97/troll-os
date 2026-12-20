import assert from 'node:assert/strict'
import {createHash} from 'node:crypto'
import {readFile} from 'node:fs/promises'
import {inflateSync} from 'node:zlib'
import test from 'node:test'
import lock from './pack-lock.json' with {type: 'json'}
import {GUIDE_CLIPS, GUIDE_FACE_NAME, GUIDE_PACK_LIMIT, loadGuidePack} from './pack.mjs'

const fixtures = await Promise.all(Object.entries(lock.packs).map(async ([file, pin]) => ({
  file, pin, bytes: await readFile(new URL(file, import.meta.url)),
})))

function unpack(bytes) {
  const end = 20 + bytes.readUInt32LE(12)
  const spec = JSON.parse(bytes.toString('utf8', 20, end))
  return {spec, bin: bytes.subarray(end + 8)}
}

function countVertices(spec) {
  return spec.meshes.flatMap(mesh => mesh.primitives)
    .reduce((total, primitive) => total + spec.accessors[primitive.attributes.POSITION].count, 0)
}

function viewData(spec, bin, index) {
  const {byteOffset = 0, byteLength} = spec.bufferViews[index]
  return bin.subarray(byteOffset, byteOffset + byteLength)
}

test('verified full and lean guides are single-resource, textured GLB v2 assets', async () => {
  assert.deepEqual(fixtures.map(({file}) => file), ['poseidon.glb', 'poseidon-lean.glb'])
  const source = await readFile(new URL(lock.source.file, import.meta.url), 'utf8')
  assert.equal(createHash('sha256').update(source.replaceAll('\r\n', '\n')).digest('hex'), lock.source.sha256,
    'Guide source changed. Run bake-guide.mjs to refresh the pack.')
  const vertexCounts = []
  for (const {bytes, pin} of fixtures) {
    assert.equal(bytes.length, pin.bytes)
    assert.ok(bytes.length <= GUIDE_PACK_LIMIT)
    assert.equal(createHash('sha256').update(bytes).digest('hex'), pin.sha256)
    assert.equal(bytes.toString('ascii', 0, 4), 'glTF')
    assert.equal(bytes.readUInt32LE(4), 2)
    assert.equal(bytes.readUInt32LE(8), bytes.length)
    const {spec, bin} = unpack(bytes)
    assert.equal(spec.buffers.length, 1)
    assert.equal(spec.buffers[0].byteLength, bin.length)
    assert.equal(spec.buffers[0].uri, undefined)
    assert.equal(spec.extensionsRequired, undefined)
    assert.ok((spec.extensionsUsed ?? []).every(extension => extension === 'KHR_materials_emissive_strength'))
    assert.equal(spec.images.length, 1)
    assert.equal(spec.images[0].uri, undefined)
    assert.equal(spec.images[0].mimeType, 'image/png')
    assert.equal(spec.textures.length, 1)
    const png = viewData(spec, bin, spec.images[0].bufferView)
    assert.equal(png.readUInt32BE(), 0x89504e47)
    assert.equal(png.readUInt32BE(16), pin.texturePixels)
    assert.equal(png.readUInt32BE(20), pin.texturePixels)
    const pixels = inflateSync(png.subarray(41, 41 + png.readUInt32BE(33)))
    assert.ok(new Set(pixels).size > 32)
    const face = spec.nodes.find(node => node.name === GUIDE_FACE_NAME)
    const primitive = spec.meshes[face.mesh].primitives[0]
    for (const key of ['POSITION', 'NORMAL', 'TEXCOORD_0']) {
      assert.ok(Number.isInteger(primitive.attributes[key]))
    }
    const {pbrMetallicRoughness: material} = spec.materials[primitive.material]
    assert.equal(material.baseColorTexture.index, 0)
    assert.ok(material.baseColorFactor.slice(0, 3).every(component => component < 1))
    const root = spec.nodes[spec.scenes[spec.scene].nodes[0]]
    assert.equal(root.extras.pantheon_id, 'poseidon')
    assert.equal(root.extras.pantheon_role, 'image')
    assert.equal(root.extras.quality, pin.quality)
    assert.deepEqual(root.extras.camera_anchor, [0.5, 0.35])
    assert.deepEqual(root.extras.subject_pivot, [0.5, 0.5])
    assert.deepEqual(Object.values(root.extras.crops).map(({width, height}) => [width, height]), [[24, 24], [20, 12]])
    assert.deepEqual(root.extras.visemes, ['rest', 'A', 'E', 'I', 'O', 'U'])
    assert.deepEqual(['beat_enter', 'beat_peak', 'beat_hold', 'beat_exit'].map(key => root.extras[key]), [0, 180, 430, 650])
    vertexCounts.push(countVertices(spec))
  }
  assert.ok(vertexCounts[1] < vertexCounts[0] * 0.75)
  assert.ok(fixtures[1].bytes.length < fixtures[0].bytes.length * 0.75)
})

test('all atlas expressions have rig tracks and independent mouth deformations', () => {
  for (const {bytes} of fixtures) {
    const {spec, bin} = unpack(bytes)
    const mouth = spec.nodes.findIndex(node => node.name === 'Expression mouth')
    const mouthMesh = spec.meshes[spec.nodes[mouth].mesh]
    assert.deepEqual(mouthMesh.extras.targetNames.slice(0, 10), GUIDE_CLIPS.slice(1))
    assert.deepEqual(mouthMesh.extras.targetNames.slice(10), ['viseme_A', 'viseme_E', 'viseme_I', 'viseme_O', 'viseme_U'])
    assert.ok(mouthMesh.primitives.every(primitive =>
      primitive.targets.every(target => Number.isInteger(target.POSITION) && Number.isInteger(target.NORMAL))))
    assert.deepEqual(spec.animations.map(animation => animation.name), GUIDE_CLIPS)
    const allWeights = spec.animations.map((animation, index) => {
      assert.ok(animation.channels.some(channel => channel.target.path === 'rotation'))
      assert.ok(animation.channels.some(channel => channel.target.path === 'scale'))
      const channel = animation.channels.find(channel => channel.target.node === mouth && channel.target.path === 'weights')
      const sampler = animation.samplers[channel.sampler]
      const accessor = spec.accessors[sampler.output]
      const data = viewData(spec, bin, accessor.bufferView)
      const weight = offset => data.readFloatLE((accessor.byteOffset ?? 0) + offset * 4)
      const values = Array.from(mouthMesh.weights, (_, index) => weight(index))
      assert.deepEqual(values, Array.from(values, (_, target) => Number(index > 0 && index - 1 === target)))
      return values
    })
    assert.equal(new Set(allWeights.map(values => values.join(','))).size, 11)
  }
})

test('runtime gate rejects absent, oversize, non-ArrayBuffer and corrupted or unpinned files before parser construction', async () => {
  const {bytes} = fixtures[0]
  const THREE = {REVISION: '187'}
  function UnreachableLoader() {
    assert.fail('loader construction must follow asset admission')
  }
  const copy = new Uint8Array(bytes).buffer
  new Uint8Array(copy)[copy.byteLength - 1] ^= 1
  await assert.rejects(loadGuidePack(THREE, UnreachableLoader), /invalid bytes|invalid, or oversized/)
  await assert.rejects(loadGuidePack(THREE, UnreachableLoader, new ArrayBuffer(GUIDE_PACK_LIMIT + 1)), /oversized/)
  await assert.rejects(loadGuidePack(THREE, UnreachableLoader, new Uint8Array(bytes)), /invalid/)
  await assert.rejects(loadGuidePack(THREE, UnreachableLoader, copy), /file hash/)
  await assert.rejects(loadGuidePack(THREE, UnreachableLoader, copy.slice(0, -1)), /size/)
  await assert.rejects(loadGuidePack({REVISION: '186'}, UnreachableLoader, copy), /unsupported loader/)
})
