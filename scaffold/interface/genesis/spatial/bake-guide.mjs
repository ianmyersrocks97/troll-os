/**
 * Offline rebake (Node 24, pinned City checkout):
 *   node scaffold/interface/genesis/spatial/bake-guide.mjs
 * Set CITY_ROOT to the existing City checkout if it differs from the default.
 * Pass --check to compare both GLBs and their lock without writing anything.
 */
import {createHash} from 'node:crypto'
import {readFile, writeFile} from 'node:fs/promises'
import {resolve} from 'node:path'
import {pathToFileURL} from 'node:url'
import {crc32, deflateSync} from 'node:zlib'
import {GUIDE_CLIPS, GUIDE_FACE_NAME, GUIDE_PACK_LIMIT} from './pack.mjs'
import lock from './pack-lock.json' with {type: 'json'}

export const cityRoot = resolve(process.env.CITY_ROOT || 'D:/hive-work/city-pin-b42edd3')
const threeRoot = resolve(cityRoot, 'node_modules/three')
const digest = bytes => createHash('sha256').update(bytes).digest('hex')
const bakeVariants = [
  {file: 'poseidon.glb', quality: 'full', texturePixels: 128, lean: false},
  {file: 'poseidon-lean.glb', quality: 'lean', texturePixels: 64, lean: true},
]

export async function pinnedThree() {
  const [installed, packageLock] = await Promise.all([
    readFile(resolve(threeRoot, 'package.json'), 'utf8'),
    readFile(resolve(cityRoot, 'package-lock.json'), 'utf8'),
  ])
  const spec = JSON.parse(installed)
  const pinned = JSON.parse(packageLock).packages['node_modules/three']
  if (spec.version !== lock.three.version || pinned?.integrity !== lock.three.integrity ||
    pinned.version !== lock.three.version || pinned.license !== lock.three.license) {
    throw new Error('Missing pinned MIT Three installation')
  }
  await Promise.all(Object.entries(lock.three.files).map(async ([file, hash]) => {
    if (digest(await readFile(resolve(threeRoot, file))) !== hash) throw new Error(`Three input changed: ${file}`)
  }))
  const load = file => import(pathToFileURL(resolve(threeRoot, file)))
  const [THREE, {GLTFExporter}, {GLTFLoader}] = await Promise.all([
    load('build/three.module.js'),
    load('examples/jsm/exporters/GLTFExporter.js'),
    load('examples/jsm/loaders/GLTFLoader.js'),
  ])
  return {THREE, GLTFExporter, GLTFLoader}
}

class OfflineFileReader {
  readAsArrayBuffer(blob) {
    void blob.arrayBuffer().then(bytes => {
      this.result = bytes
      this.onloadend?.()
    }, error => {
      this.error = error
      this.onerror?.()
    })
  }
}

function pngChunk(type, data) {
  const bytes = Buffer.alloc(data.length + 12)
  bytes.writeUInt32BE(data.length)
  bytes.write(type, 4, 'ascii')
  bytes.writeUInt32BE(crc32(Buffer.concat([bytes.subarray(4, 8), data])), data.length + 8)
  data.copy(bytes, 8)
  return bytes
}

// The mold's UV has its front at u=.5 and its chin at v=0. Tint the existing
// face material with diffuse weathering around the cheeks and temple.
function facePng(size, [left, bottom, right, top]) {
  const stride = size * 4 + 1
  const raster = Buffer.alloc(stride * size)
  const gaussian = (a, b, width, height) => Math.exp(-((a / width) ** 2 + (b / height) ** 2))
  for (let y = 0; y < size; y++) {
    for (let x = 0; x < size; x++) {
      const u = (x / (size - 1) - left) / (right - left)
      const v = (y / (size - 1) - bottom) / (top - bottom)
      const cheek = gaussian(Math.abs(u - 0.5) - 0.26, v - 0.46, 0.16, 0.15)
      const temple = gaussian(Math.abs(u - 0.5) - 0.39, v - 0.69, 0.10, 0.20)
      const freckles = Math.max(0, Math.sin(171 * u + 47 * v) * Math.sin(117 * v - 31 * u)) ** 14
      const marbling = (1 + Math.sin(36 * u + Math.cos(24 * v)) * Math.sin(41 * v)) * 2
      const offset = y * stride + 1 + 4 * x
      raster[offset] = Math.round(254 - temple * 12 - cheek * 6 - freckles * cheek * 14)
      raster[offset + 1] = Math.round(251 - marbling - temple * 11 - cheek * 26 - freckles * cheek * 23)
      raster[offset + 2] = Math.round(248 - marbling - temple * 4 - cheek * 21 - freckles * cheek * 17)
      raster[offset + 3] = 255
    }
  }
  const header = Buffer.alloc(13)
  header.writeUInt32BE(size)
  header.writeUInt32BE(size, 4)
  header[8] = 8
  header[9] = 6
  return Buffer.concat([
    Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]),
    pngChunk('IHDR', header),
    pngChunk('IDAT', deflateSync(raster, {level: 9})),
    pngChunk('IEND', Buffer.alloc(0)),
  ])
}

function embedFaceTexture(glb, texture) {
  const source = Buffer.from(glb)
  const jsonEnd = 20 + source.readUInt32LE(12)
  const spec = JSON.parse(source.toString('utf8', 20, jsonEnd))
  const bin = source.subarray(jsonEnd + 8)
  const extraBin = Buffer.alloc(Math.ceil(texture.length / 4) * 4)
  texture.copy(extraBin)
  const material = spec.materials.find(candidate => candidate.name === 'Poseidon face pigment')
  if (!material?.pbrMetallicRoughness || spec.images?.length || spec.buffers.length !== 1) {
    throw new Error('Unexpected Poseidon texture layout')
  }
  spec.images = [{name: 'Poseidon face pigment', mimeType: 'image/png', bufferView: spec.bufferViews.length}]
  spec.textures = [{source: 0, sampler: 0}]
  spec.samplers = [{magFilter: 9729, minFilter: 9987, wrapS: 10497, wrapT: 33071}]
  spec.bufferViews.push({buffer: 0, byteOffset: bin.length, byteLength: texture.length})
  spec.buffers[0].byteLength = bin.length + extraBin.length
  material.pbrMetallicRoughness.baseColorTexture = {index: 0}
  const json = Buffer.from(JSON.stringify(spec))
  const jsonPadded = Buffer.alloc(Math.ceil(json.length / 4) * 4, 0x20)
  json.copy(jsonPadded)
  const header = Buffer.alloc(20)
  header.writeUInt32LE(0x46546c67)
  header.writeUInt32LE(2, 4)
  header.writeUInt32LE(header.length + jsonPadded.length + 8 + spec.buffers[0].byteLength, 8)
  header.writeUInt32LE(jsonPadded.length, 12)
  header.writeUInt32LE(0x4e4f534a, 16)
  const binHeader = Buffer.alloc(8)
  binHeader.writeUInt32LE(spec.buffers[0].byteLength)
  binHeader.writeUInt32LE(0x004e4942, 4)
  return Buffer.concat([header, jsonPadded, binHeader, bin, extraBin])
}

function mouthTargets(guide, mouth) {
  if (typeof guide.shapeMouth !== 'function') throw new Error('Poseidon sculpt is missing its mouth shaper')
  const {geometry} = mouth
  const attributes = ['position', 'normal']
  guide.pose(0)
  for (const attribute of attributes) geometry.morphAttributes[attribute] = []
  function capture(name) {
    for (const attribute of attributes) {
      const target = geometry.getAttribute(attribute).clone()
      target.name = name
      geometry.morphAttributes[attribute].push(target)
    }
  }
  for (let index = 1; index < GUIDE_CLIPS.length; index++) {
    guide.pose(index)
    capture(GUIDE_CLIPS[index])
  }
  const visemes = {A: [.69, .17], E: [.31, .72], I: [.16, .59], O: [.72, -.42], U: [.31, -.43]}
  for (const [name, shape] of Object.entries(visemes)) {
    guide.shapeMouth(...shape)
    capture(`viseme_${name}`)
  }
  guide.pose(0)
  mouth.updateMorphTargets()
  return ['rest', ...Object.keys(visemes)]
}

function rigAnimations(THREE, guide, mouth) {
  const fields = [
    ['position', THREE.VectorKeyframeTrack],
    ['quaternion', THREE.QuaternionKeyframeTrack],
    ['scale', THREE.VectorKeyframeTrack],
  ]
  const nodes = []
  guide.root.traverse(node => {
    if (node !== guide.root) nodes.push(node)
  })
  const channels = nodes.flatMap(node => fields.map(([field, Track]) => ({
    target: `${node.uuid}.${field}`, Track, node, field, dynamic: false, baseline: null,
  })))
  const duration = 4.6
  const frameCount = 55
  const times = Array.from({length: frameCount + 1}, (_, frame) => frame * duration / frameCount)
  times.push(3.63)
  times.sort((a, b) => a - b)
  const samples = GUIDE_CLIPS.map((name, index) => {
    const frames = times.map(time => {
      guide.pose(index, time === duration ? 0 : time)
      return channels.map(channel => {
        const value = channel.node[channel.field].toArray()
        channel.baseline ??= value
        channel.dynamic ||= value.some((part, i) => Math.abs(part - channel.baseline[i]) > 1e-7)
        return value
      })
    })
    return {name, index, frames}
  })
  guide.pose(0)
  return samples.map(({name, index, frames}) => {
    const tracks = channels.flatMap(({target, Track, dynamic}, channel) => dynamic
      ? [new Track(target, times, frames.flatMap(frame => frame[channel]))]
      : [])
    const weights = mouth.morphTargetInfluences.map((_, target) => Number(index > 0 && index - 1 === target))
    tracks.push(new THREE.NumberKeyframeTrack(`${mouth.uuid}.morphTargetInfluences`, [0, duration], [...weights, ...weights]))
    return new THREE.AnimationClip(name, duration, tracks).optimize()
  })
}

async function bake({THREE, GLTFExporter}, createGuide, variant) {
  const guide = createGuide(THREE, {god: 'poseidon', lean: variant.lean})
  const face = guide.root.getObjectByName(GUIDE_FACE_NAME)
  const mouth = guide.root.getObjectByName('Expression mouth')
  if (!face?.geometry?.getAttribute('uv') || !face.userData.frontUV || !mouth?.geometry) {
    guide.dispose()
    throw new Error('Poseidon sculpt is missing its face UV or expression mouth')
  }
  try {
    face.material.name = 'Poseidon face pigment'
    Object.assign(guide.root.userData, {
      scene_id: 'poseidon-workshop-portrait',
      pantheon_id: 'poseidon',
      pantheon_role: 'image',
      hive_domain_id: 'slot:domain:D08',
      zoom_min: 'Z2',
      zoom_max: 'Z3',
      quality: variant.quality,
      interaction_zone: 'workshop_portrait',
      mock_mode: 'presentational',
      prop_substitute: 'trident_glyph',
      camera_anchor: [0.5, 0.35],
      subject_pivot: [0.5, 0.5],
      ui_left_safe: [0, 0, 1 / 12, 1],
      ui_right_safe: [11 / 12, 0, 1 / 12, 1],
      crops: {
        micro: {width: 24, height: 24, targetY: 1.93, orthographicHeight: 4.2},
        watch: {width: 20, height: 12, targetY: 2.9, orthographicHeight: 2.2},
      },
      base16_palette_seed: '#81d3e4',
      beat_enter: 0,
      beat_peak: 180,
      beat_hold: 430,
      beat_exit: 650,
      visemes: mouthTargets(guide, mouth),
    })
    const animations = rigAnimations(THREE, guide, mouth)
    const glb = await new GLTFExporter().parseAsync(guide.root, {binary: true, animations})
    const bytes = embedFaceTexture(glb, facePng(variant.texturePixels, face.userData.frontUV))
    if (bytes.length > GUIDE_PACK_LIMIT) throw new Error(`Oversized guide: ${variant.file}`)
    return bytes
  } finally {
    guide.dispose()
  }
}

async function main() {
  const engine = await pinnedThree()
  const check = process.argv.includes('--check')
  const lockPath = new URL('./pack-lock.json', import.meta.url)
  const guidePath = new URL('./guide.mjs', import.meta.url)
  const source = await readFile(guidePath, 'utf8')
  const {createGuide} = await import(guidePath)
  const next = {...lock, source: {file: 'guide.mjs', sha256: digest(source.replaceAll('\r\n', '\n'))}, packs: {}}
  globalThis.FileReader ??= OfflineFileReader
  const artifacts = []
  for (const variant of bakeVariants) {
    const bytes = await bake(engine, createGuide, variant)
    const target = new URL(variant.file, import.meta.url)
    artifacts.push({target, bytes})
    next.packs[variant.file] = {
      bytes: bytes.length, sha256: digest(bytes), quality: variant.quality, texturePixels: variant.texturePixels,
    }
    console.log(variant.file, bytes.length, next.packs[variant.file].sha256)
  }
  if (await readFile(guidePath, 'utf8') !== source) throw new Error('Guide source changed during the bake')
  const text = `${JSON.stringify(next, null, 2)}\n`
  artifacts.push({target: lockPath, bytes: Buffer.from(text)})
  if (check) {
    for (const {target, bytes} of artifacts) {
      if (!(await readFile(target)).equals(bytes)) throw new Error(`Rebake ${target.pathname.split('/').at(-1)}`)
    }
  } else {
    for (const {target, bytes} of artifacts) await writeFile(target, bytes)
  }
}

if (process.argv[1] && pathToFileURL(resolve(process.argv[1])).href === import.meta.url) await main()
