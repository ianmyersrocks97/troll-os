import {EMOTION_POSES} from './beat.mjs'
import lock from './pack-lock.json' with {type: 'json'}

export const GUIDE_FACE_NAME = 'guide-face-uv'
export const GUIDE_CLIPS = Object.freeze(EMOTION_POSES.map(pose => pose.toUpperCase()))
export const GUIDE_PACK_LIMIT = 4 * 1024 * 1024
const gltfMagic = 0x46546c67
const jsonChunk = 0x4e4f534a
const binChunk = 0x004e4942

function invalid(message) {
  return new Error(`Poseidon guide pack: ${message}`)
}

function inspectPack(bytes, metadata) {
  const view = new DataView(bytes)
  const binStart = 20 + view.getUint32(12, true)
  if (view.getUint32(0, true) !== gltfMagic || view.getUint32(4, true) !== 2 ||
    view.getUint32(8, true) !== bytes.byteLength || view.getUint32(16, true) !== jsonChunk ||
    binStart % 4 !== 0 || binStart + 8 > bytes.byteLength ||
    view.getUint32(binStart + 4, true) !== binChunk ||
    binStart + 8 + view.getUint32(binStart, true) !== bytes.byteLength) {
    throw invalid('invalid binary glTF framing')
  }
  const spec = JSON.parse(new TextDecoder('utf-8', {fatal: true}).decode(new Uint8Array(bytes, 20, binStart - 20)))
  const image = spec.images?.[0]
  const imageView = spec.bufferViews?.[image?.bufferView]
  const binaryLength = view.getUint32(binStart, true)
  if (spec.asset?.version !== '2.0' || spec.buffers?.length !== 1 ||
    spec.buffers[0].uri !== undefined || spec.buffers[0].byteLength !== binaryLength ||
    spec.images?.length !== 1 || spec.textures?.length !== 1 || spec.textures[0].source !== 0 ||
    image.uri !== undefined || image.mimeType !== 'image/png' ||
    imageView?.buffer !== 0 || !Number.isInteger(imageView.byteOffset) || imageView.byteOffset < 0 ||
    !Number.isInteger(imageView.byteLength) || imageView.byteLength < 24 ||
    imageView.byteOffset + imageView.byteLength > binaryLength ||
    spec.extensionsRequired?.length ||
    spec.extensionsUsed?.some(extension => extension !== 'KHR_materials_emissive_strength')) {
    throw invalid('unsupported embedded resources')
  }
  const imageStart = binStart + 8 + imageView.byteOffset
  if (view.getUint32(imageStart) !== 0x89504e47 || view.getUint32(imageStart + 4) !== 0x0d0a1a0a ||
    view.getUint32(imageStart + 12) !== 0x49484452 ||
    view.getUint32(imageStart + 16) !== metadata.texturePixels ||
    view.getUint32(imageStart + 20) !== metadata.texturePixels) {
    throw invalid('unsupported embedded PNG')
  }
}

async function admittedBytes(bytes) {
  if (!(bytes instanceof ArrayBuffer) || bytes.byteLength < 32 || bytes.byteLength > GUIDE_PACK_LIMIT) {
    throw invalid('missing, invalid, or oversized bytes')
  }
  const matches = Object.values(lock.packs).filter(pin => pin.bytes === bytes.byteLength)
  if (!matches.length) throw invalid('unrecognized size')
  if (!globalThis.crypto?.subtle) throw invalid('file verification unavailable')
  const copy = bytes.slice(0)
  const hash = new Uint8Array(await globalThis.crypto.subtle.digest('SHA-256', copy))
  const hex = Array.from(hash, byte => byte.toString(16).padStart(2, '0')).join('')
  const metadata = matches.find(pin => pin.sha256 === hex)
  if (!metadata) throw invalid('unrecognized file hash')
  inspectPack(copy, metadata)
  return {copy, metadata}
}

function disposeTree(tree) {
  const geometries = new Set()
  const materials = new Set()
  const textures = new Set()
  tree?.traverse(node => {
    if (node.geometry) geometries.add(node.geometry)
    for (const material of [node.material].flat()) {
      if (material) materials.add(material)
    }
  })
  for (const material of materials) {
    for (const field of Object.values(material)) {
      if (field?.isTexture) textures.add(field)
    }
    material.dispose()
  }
  for (const texture of textures) texture.dispose()
  for (const geometry of geometries) geometry.dispose()
}

/**
 * Open an admitted local Poseidon pack. Embedded PNGs use ImageLoader through
 * TextureLoader so img-src blob: is sufficient even when connect-src is none.
 * Call pose with elapsed seconds for the selected expression. dispose owns
 * the loaded GPU resources and removes the guide from its parent.
 */
export async function loadGuidePack(THREE, GLTFLoader, bytes) {
  if (THREE?.REVISION !== '187' || typeof GLTFLoader !== 'function') throw invalid('unsupported loader')
  const {copy, metadata} = await admittedBytes(bytes)
  const manager = new THREE.LoadingManager()
  const blobUrls = new Set()
  manager.setURLModifier(url => {
    if (!url.startsWith('blob:')) throw invalid('external resource refused')
    blobUrls.add(url)
    return url
  })
  const loader = new GLTFLoader(manager)
  loader.register(parser => {
    parser.textureLoader = new THREE.TextureLoader(manager)
    return {name: 'GENESIS_EmbeddedGuideTexture'}
  })
  let gltf
  try {
    gltf = await loader.parseAsync(copy, '')
  } finally {
    for (const url of blobUrls) URL.revokeObjectURL(url)
  }
  const root = gltf.scene?.children[0]
  const face = root?.getObjectByName(GUIDE_FACE_NAME)
  const image = face?.material?.map?.image
  const clips = new Map(gltf.animations.map(clip => [clip.name, clip]))
  if (gltf.scene?.children.length !== 1 || root?.userData?.pantheon_id !== 'poseidon' ||
    root.userData.quality !== metadata.quality || !face?.geometry?.getAttribute('uv') ||
    image?.naturalWidth !== metadata.texturePixels || image?.naturalHeight !== metadata.texturePixels ||
    clips.size !== GUIDE_CLIPS.length || gltf.animations.length !== GUIDE_CLIPS.length ||
    GUIDE_CLIPS.some(name => !(clips.get(name)?.duration > 0))) {
    disposeTree(gltf.scene)
    throw invalid('missing rig, animation, or decoded face texture')
  }

  const mixer = new THREE.AnimationMixer(root)
  let action = null
  let disposed = false
  function pose(emotionIndex, seconds = 0) {
    if (disposed) return
    const name = Number.isInteger(emotionIndex) ? GUIDE_CLIPS[emotionIndex] : undefined
    const clip = clips.get(name ?? GUIDE_CLIPS[0])
    if (action?.getClip() !== clip) {
      action?.stop()
      action = mixer.clipAction(clip).reset().play()
    }
    const elapsed = Number.isFinite(seconds) ? Math.max(0, seconds) : 0
    mixer.setTime(elapsed % clip.duration)
  }
  function dispose() {
    if (disposed) return
    disposed = true
    mixer.stopAllAction()
    mixer.uncacheRoot(root)
    root.removeFromParent()
    disposeTree(root)
  }
  root.removeFromParent()
  pose(0)
  return {root, pose, dispose}
}
