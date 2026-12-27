import assert from 'node:assert/strict'
import {createHash} from 'node:crypto'
import {readFile} from 'node:fs/promises'
import test from 'node:test'
import lock from './pack-lock.json' with {type: 'json'}
import {GUIDES} from './boards.mjs'
import {pathToFileURL} from 'node:url'
import {cityRequire} from '../../grid05a/build.mjs'
import {ACT_CLIPS, GUIDE_CLIPS, LIFE_CLIPS, GUIDE_FACE_NAME, GUIDE_PACK_LIMIT, loadGuidePack} from './pack.mjs'

const fixtures = await Promise.all(Object.entries(lock.packs).map(async ([file, pin]) => ({
  file, pin, bytes: await readFile(new URL(file, import.meta.url)),
})))

function unpack(bytes) {
  const end = 20 + bytes.readUInt32LE(12)
  const spec = JSON.parse(bytes.toString('utf8', 20, end))
  return {spec, bin: bytes.subarray(end + 8)}
}

function jpegSize(data) {
  assert.equal(data.readUInt16BE(), 0xffd8)
  for (let i = 2; i < data.length; i += 2 + data.readUInt16BE(i + 2)) {
    if ([0xc0, 0xc1, 0xc2].includes(data[i + 1])) return [data.readUInt16BE(i + 7), data.readUInt16BE(i + 5)]
  }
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
  assert.deepEqual(fixtures.map(({file}) => file), GUIDES.flatMap(({id}) => [id + '.glb', id + '-lean.glb']))
  const source = await readFile(new URL(lock.source.file, import.meta.url), 'utf8')
  assert.equal(createHash('sha256').update(source.replaceAll('\r\n', '\n')).digest('hex'), lock.source.sha256,
    'The packer changed. Run pipelines/pantheon_3d/pack_home.py to refresh the packs.')
  const vertexCounts = {}
  for (const {file, bytes, pin} of fixtures) {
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
    assert.equal(spec.images.length, 6)
    const guide = GUIDES.find(({id}) => id === pin.god)
    const name = guide.id === 'genie' ? 'Genie' : guide.name   // the packed file keeps its own part names, whatever he is called on screen
    for (const image of spec.images) {
      assert.equal(image.uri, undefined)
      assert.equal(image.mimeType, 'image/jpeg')
      assert.deepEqual(jpegSize(viewData(spec, bin, image.bufferView)), image.name === name + ' colour' ? [pin.texturePixels, pin.texturePixels] : [512, 512])
    }
    const face = spec.nodes.find(node => node.name === GUIDE_FACE_NAME)
    const primitive = spec.meshes[face.mesh].primitives[0]
    for (const key of ['POSITION', 'NORMAL', 'TEXCOORD_0', 'JOINTS_0', 'WEIGHTS_0']) {
      assert.ok(Number.isInteger(primitive.attributes[key]))
    }
    const {pbrMetallicRoughness: material} = spec.materials[primitive.material]
    assert.equal(spec.images[spec.textures[material.baseColorTexture.index].source].name, name + ' colour')
    const root = spec.nodes[spec.scenes[spec.scene].nodes[0]]
    assert.equal(root.extras.pantheon_id, pin.god)
    assert.equal(root.extras.pantheon_role, guide.role)
    assert.ok(root.extras.girth > .2 && root.extras.girth < 1)
    // One item each: upright in the right fist, or belonging to a hand bone.
    const [item, ...more] = spec.nodes.filter(node => node.extras?.item), at = spec.nodes.indexOf(item)
    assert.equal(more.length, 0)
    const holder = spec.nodes.find(node => node.children?.includes(at))
    if (item.extras.stands) assert.equal(holder, root)
    else assert.match(holder.name, /^J_Bip_[LR]_Hand$/)
    assert.equal(root.extras.quality, pin.quality)
    assert.deepEqual(root.extras.camera_anchor, [0.5, 0.35])
    assert.deepEqual(root.extras.subject_pivot, [0.5, 0.5])
    assert.deepEqual(Object.values(root.extras.crops).map(({width, height}) => [width, height]), [[24, 24], [20, 12]])
    assert.deepEqual(root.extras.visemes, ['rest'])
    assert.deepEqual(['beat_enter', 'beat_peak', 'beat_hold', 'beat_exit'].map(key => root.extras[key]), [0, 420, 600, 750])
    vertexCounts[file] = countVertices(spec)
  }
  for (const {id} of GUIDES) {
    assert.ok(vertexCounts[id + '-lean.glb'] < vertexCounts[id + '.glb'] * 0.75)
    assert.ok(lock.packs[id + '-lean.glb'].bytes < lock.packs[id + '.glb'].bytes * 0.75)
  }
})

test('every expression, breathing, walking and act move real bones; each expression ends in its own pose', () => {
  const styles = new Set()
  for (const {bytes, pin} of fixtures) {
    const {spec, bin} = unpack(bytes)
    const joints = new Set(spec.skins[0].joints)
    const fingers = [...joints].filter(j => /^J_Bip_[LR]_(Thumb|Index|Middle|Ring|Little)[123]$/.test(spec.nodes[j].name)).length
    assert.equal(joints.size - fingers, 22)
    assert.deepEqual(spec.animations.map(clip => clip.name), [...GUIDE_CLIPS, ...LIFE_CLIPS, ...ACT_CLIPS])
    const thing = spec.nodes.findIndex(node => node.extras?.item)
    const read = index => {
      const accessor = spec.accessors[index], data = viewData(spec, bin, accessor.bufferView)
      const width = {SCALAR: 1, VEC3: 3, VEC4: 4}[accessor.type]
      return Array.from({length: accessor.count}, (_, row) => Array.from({length: width}, (_, i) => data.readFloatLE((row * width + i) * 4)))
    }
    const skin = spec.meshes[spec.nodes.find(node => node.name === GUIDE_FACE_NAME).mesh], shapes = skin.extras.targetNames.length
    const faces = new Map()
    const ends = spec.animations.map(clip => clip.channels.map(channel => {
      const {input, output} = clip.samplers[channel.sampler], times = read(input).flat()
      let rows = read(output)
      if (channel.target.path === 'weights') {
        assert.equal(spec.nodes[channel.target.node].name, GUIDE_FACE_NAME)
        const flat = rows.flat()
        rows = times.map((_, i) => flat.slice(i * shapes, (i + 1) * shapes))
        assert.equal(flat.length, times.length * shapes)
        assert.ok(flat.every(v => v >= 0 && v <= 1))
        if (!['WALK', ...ACT_CLIPS].includes(clip.name)) faces.set(clip.name, rows)
      } else assert.ok(joints.has(channel.target.node) || (clip.name === 'WORK' || fingers) && channel.target.node === thing)
      assert.equal(times.length, rows.length)
      assert.ok(times.every((time, i) => i ? time > times[i - 1] : time === 0))
      if (channel.target.path === 'rotation') for (const q of rows) assert.ok(Math.abs(Math.hypot(...q) - 1) < 1e-5)
      if (LIFE_CLIPS.includes(clip.name)) rows[0].forEach((v, i) => assert.ok(Math.abs(v - rows.at(-1)[i]) < 1e-5, clip.name + ' loops without a jump'))
      return rows.at(-1).map(v => v.toFixed(4))
    }).join())
    assert.equal(new Set(ends.slice(0, GUIDE_CLIPS.length)).size, GUIDE_CLIPS.length)
    // The face itself moves: no two expressions share one, only a neutral face is at rest, and he blinks while he breathes.
    assert.equal(new Set(GUIDE_CLIPS.map(name => faces.get(name).at(-1).map(v => v.toFixed(3)).join())).size, GUIDE_CLIPS.length)
    for (const name of GUIDE_CLIPS) assert.equal(Math.max(...faces.get(name).at(-1)) > .3, name !== 'NEUTRAL', name)
    assert.ok(faces.get('BREATHE').some(row => row[skin.extras.targetNames.indexOf('blink')] === 1))
    if (pin.quality === 'full') styles.add(ends.slice(0, GUIDE_CLIPS.length).join())
  }
  assert.equal(styles.size, GUIDES.length, 'every god has gestures of their own')
})

test('a task is his own, begins and ends as he stands, and hits inside the clip', () => {
  const kinds = ['strike', 'ripple', 'bolt', 'sound', 'write', 'glow', 'orbit'], tasks = new Set()
  for (const {file, bytes, pin} of fixtures) {
    const {spec, bin} = unpack(bytes), root = spec.nodes[spec.scenes[0].nodes[0]], item = spec.nodes.findIndex(node => node.extras?.item)
    const row = (accessor, at) => {
      const {bufferView, type, count} = spec.accessors[accessor], width = {SCALAR: 1, VEC3: 3, VEC4: 4}[type], data = viewData(spec, bin, bufferView)
      return Array.from({length: width}, (_, i) => data.readFloatLE(((at < 0 ? count + at : at) * width + i) * 4))
    }
    const stand = new Map(spec.animations[0].channels.map(({sampler, target}) => [target.node + target.path, row(spec.animations[0].samplers[sampler].output, 0)]))
    const same = (a, b, label) => assert.ok(a.length === 4 ? Math.abs(a.reduce((sum, v, i) => sum + v * b[i], 0)) > 1 - 1e-6 : a.every((v, i) => Math.abs(v - b[i]) < 1e-5), label)
    const lengths = {}
    for (const name of ACT_CLIPS) {
      const clip = spec.animations.find(clip => clip.name === name)
      lengths[name] = Math.max(...clip.samplers.map(({input}) => row(input, -1)[0]))
      const animated = new Set(clip.channels.map(({target}) => target.node + target.path))
      for (const key of stand.keys()) assert.ok(animated.has(key), `${file} ${name} leaves nothing to the bind pose`)
      for (const {sampler, target} of clip.channels) {
        if (target.path === 'weights') continue
        const node = spec.nodes[target.node], {output} = clip.samplers[sampler]
        const rest = target.node !== item && stand.get(target.node + target.path) || node[target.path] || {rotation: [0, 0, 0, 1], scale: [1, 1, 1]}[target.path]
        for (const end of [0, -1]) same(row(output, end), rest, `${file} ${name} ${node.name} ${target.path}`)
        if (target.node === item) assert.ok(!node.extras.stands || target.path !== 'translation', 'the fist places a staff')
      }
    }
    const {hit, kind} = root.extras.work, holder = spec.nodes.find(node => node.children?.includes(item))
    assert.ok(lengths.WORK >= 2.4 && lengths.WORK <= 4, file)
    for (const name of ['GIVE', 'TAKE']) assert.ok(Math.abs(lengths[name] - 1.6) < 1e-6)
    assert.ok(hit.length > 0 && hit.every((t, i) => t > (hit[i - 1] ?? .2) && t < lengths.WORK - .3), file)
    assert.ok(kinds.includes(kind))
    assert.equal(root.extras.free, holder.name === 'J_Bip_L_Hand' ? 'R' : 'L')
    const {min, max} = spec.accessors[spec.meshes[spec.nodes[item].mesh].primitives[0].attributes.POSITION]
    assert.ok(spec.nodes[item].extras.tip.every((v, i) => v >= min[i] - .001 && v <= max[i] + .001))
    const work = spec.animations.find(clip => clip.name === 'WORK')
    if (pin.quality === 'full') tasks.add(work.channels.map(({sampler}) => { const {bufferView} = spec.accessors[work.samplers[sampler].output]; return createHash('sha1').update(viewData(spec, bin, bufferView)).digest('hex') }).join())
  }
  assert.equal(tasks.size, GUIDES.length, 'no two gods share a task')
})

test('a fist says where it closes, and there the shaft runs; a pack that says nothing stands as before', async () => {
  const at = cityRequire.resolve('three').replaceAll('\\', '/').replace(/build\/[^/]*$/, '')
  const THREE = await import(pathToFileURL(at + 'build/three.module.js'))
  const {GLTFLoader} = await import(pathToFileURL(at + 'examples/jsm/loaders/GLTFLoader.js'))
  globalThis.self ??= globalThis
  const {bytes, pin} = fixtures.find(({file}) => file === 'poseidon-lean.glb')
  class TextureLoader extends THREE.TextureLoader {
    load(url, done) { const texture = new THREE.Texture({naturalWidth: pin.texturePixels, naturalHeight: pin.texturePixels}); queueMicrotask(() => done(texture)); return texture }
  }
  const god = await loadGuidePack({...THREE, TextureLoader}, GLTFLoader, new Uint8Array(bytes).buffer)
  let staff
  god.root.traverse(node => { if (node.userData.item) staff = node })
  const {stands} = staff.userData, hand = god.root.getObjectByName('J_Bip_R_Hand'), old = staff.position.clone().set(0, 0, 0)
  god.pose(0, 0, {}); old.copy(staff.position)
  Object.assign(staff.userData, {palm: [-.1, -.05, .04], core: [.01, -.02], stands: 1})          // held low, so the floor does not push it up
  god.pose(0, 0, {act: {name: 'WORK', time: god.work.hit[0], weight: 1}})
  god.root.updateMatrixWorld(true)
  const fist = hand.localToWorld(new THREE.Vector3(-.1, -.05, .04)), core = staff.localToWorld(new THREE.Vector3(.01, staff.userData.stands, -.02).divide(staff.scale))
  assert.ok(fist.distanceTo(core) < 1e-4, `${fist.toArray()} ${core.toArray()}`)
  Object.assign(staff.userData, {palm: undefined, core: undefined, stands})
  god.pose(0, 0, {})
  assert.ok(old.distanceTo(staff.position) < 1e-9)
})

test('an act blends over the expression, leaves no trace, and its light goes out completely', async () => {
  const at = cityRequire.resolve('three').replaceAll('\\', '/').replace(/build\/[^/]*$/, '')
  const THREE = await import(pathToFileURL(at + 'build/three.module.js'))
  const {GLTFLoader} = await import(pathToFileURL(at + 'examples/jsm/loaders/GLTFLoader.js'))
  globalThis.self ??= globalThis
  let pixels
  // Node decodes no pictures: a size is all the loader asks of them here.
  class TextureLoader extends THREE.TextureLoader {
    load(url, done) { const texture = new THREE.Texture({naturalWidth: pixels, naturalHeight: pixels}); queueMicrotask(() => done(texture)); return texture }
  }
  for (const {bytes, pin} of fixtures.filter(({pin}) => pin.quality === 'lean')) {
    pixels = pin.texturePixels
    const god = await loadGuidePack({...THREE, TextureLoader}, GLTFLoader, new Uint8Array(bytes).buffer)
    const nodes = [], point = new THREE.Vector3()
    god.root.traverse(node => nodes.push(node))
    const item = nodes.find(node => node.userData.item), face = nodes.find(node => node.name === GUIDE_FACE_NAME)
    const now = () => [...nodes.flatMap(node => [...node.matrixWorld.elements]), ...face.morphTargetInfluences]
    const gap = (a, b) => Math.max(...a.map((v, i) => Math.abs(v - b[i])))
    const life = {breathing: 1.3, breathe: 1, strides: .3, walk: 0}, deed = {name: 'WORK', time: god.work.hit[0], weight: 1}
    const look = (emotion, act, more) => { god.pose(emotion, .5, {...life, ...more, act}); return now() }
    const plain = look(2), acting = look(2, deed)
    assert.ok(gap(plain, acting) > .05, pin.god)
    assert.deepEqual(look(2), plain, 'no act: exactly the pose it was')
    assert.deepEqual(look(2, {...deed, weight: 0}), plain)
    assert.deepEqual(look(2, {...deed, time: deed.time + god.work.duration}).map(v => +v.toFixed(6)), acting.map(v => +v.toFixed(6)), 'WORK wraps')
    for (const name of ['GIVE', 'TAKE']) assert.ok(gap(look(0, {name, time: 9, weight: 1}), look(0)) < 1e-5, name + ' stops as he stands')
    assert.ok(gap(look(0, {...deed, time: 0}), look(0)) < 1e-5)
    const half = look(2, {...deed, weight: .5})
    assert.ok(gap(half, plain) > .02 && gap(half, acting) > .02)
    assert.ok(gap(look(2, deed, {walk: 1}), look(2, undefined, {walk: 1})) < 1e-5, 'walking wins')

    // the reach: forward of him, between hip and chin, still for as long as the other hand needs
    god.pose(0, 0, {act: {name: 'GIVE', time: .6, weight: 1}})
    const hand = god.freeHand(new THREE.Vector3())
    assert.ok(hand.z > .8 && hand.y > 1.8 && hand.y < god.headPosition(point).y + .1, `${pin.god} ${hand.toArray()} ${point.toArray()}`)
    god.pose(0, 0, {act: {name: 'TAKE', time: 1, weight: 1}})
    assert.ok(hand.distanceTo(god.freeHand(point)) < .12)

    // a thump leaves the floor and lands on it; nothing goes through it
    const box = new THREE.Box3(), low = time => { god.pose(0, 0, {act: {...deed, time}}); return box.setFromObject(item, true).min.y }
    const lows = Array.from({length: 40}, (_, i) => low(i / 40 * god.work.duration))
    assert.ok(Math.min(...lows) > -.03, `${pin.god} ${Math.min(...lows)}`)
    if (god.work.kind === 'ripple') for (const t of god.work.hit) { assert.ok(low(t) < .02); assert.ok(low(t - .2) > .2) }
    look(0, deed)
    assert.ok(box.setFromObject(item, true).distanceToPoint(god.itemPoint(point)) < .05, `${pin.god}: its working end is on the item`)

    const {material} = item, before = [material.emissive.getHex(), material.emissiveIntensity]
    god.glow(2, 0xffaa33)
    assert.deepEqual([material.emissive.getHex(), material.emissiveIntensity], [0xffaa33, 2])
    assert.notEqual(face.material, material)
    god.glow(0)
    assert.deepEqual([material.emissive.getHex(), material.emissiveIntensity], before)
    god.dispose()
  }
})

test('every face shape moves only the skin around it, far enough to see and never far enough to tear', () => {
  for (const {file, bytes} of fixtures) {
    const {spec, bin} = unpack(bytes)
    const {primitives: [skin], extras: {targetNames}} = spec.meshes[spec.nodes.find(node => node.name === GUIDE_FACE_NAME).mesh]
    assert.deepEqual(targetNames, ['blink', 'wide', 'browUpL', 'browUpR', 'browDown', 'browSad', 'smile', 'frown', 'open'])
    assert.equal(skin.targets.length, targetNames.length)
    const total = spec.accessors[skin.attributes.POSITION].count
    skin.targets.forEach(({POSITION}, i) => {
      const {count, sparse} = spec.accessors[POSITION], label = `${file} ${targetNames[i]}`
      assert.equal(count, total)
      const at = viewData(spec, bin, sparse.indices.bufferView), by = viewData(spec, bin, sparse.values.bufferView)
      let far = 0
      for (let k = 0; k < sparse.count; k++) {
        assert.ok(at.readUInt16LE(k * 2) < total && (!k || at.readUInt16LE(k * 2) > at.readUInt16LE(k * 2 - 2)), label)
        far = Math.max(far, Math.hypot(...[0, 4, 8].map(o => by.readFloatLE(k * 12 + o))))
      }
      assert.ok(sparse.count > 40 && sparse.count < total * .7, `${label}: ${sparse.count} of ${total} points`)
      assert.ok(far > .0025 && far < .05, `${label}: ${far} m`)
    })
    const mouth = spec.nodes.findIndex(node => node.name === 'Mouth')
    assert.equal(spec.nodes.find(node => node.children?.includes(mouth)).name, 'J_Bip_C_Head')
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
  const {god, quality} = fixtures[0].pin, good = new Uint8Array(bytes).buffer
  await assert.rejects(loadGuidePack(THREE, UnreachableLoader, good, {god: 'nobody'}), /another guide/)       // an admitted pack in the wrong slot
  await assert.rejects(loadGuidePack(THREE, UnreachableLoader, good, {god, quality: quality === 'lean' ? 'full' : 'lean'}), /quality/)
  await assert.rejects(loadGuidePack({REVISION: '186'}, UnreachableLoader, copy), /unsupported loader/)
})
