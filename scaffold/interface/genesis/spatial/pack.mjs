import {EMOTION_POSES} from './beat.mjs'
import lock from './pack-lock.json' with {type: 'json'}

export const GUIDE_FACE_NAME = 'guide-face-uv'
export const GUIDE_CLIPS = Object.freeze(EMOTION_POSES.map(pose => pose.toUpperCase()))
export const LIFE_CLIPS = Object.freeze(['BREATHE', 'WALK'])
export const ACT_CLIPS = Object.freeze(['WORK', 'GIVE', 'TAKE'])
export const GUIDE_PACK_LIMIT = 4 * 1024 * 1024
const gltfMagic = 0x46546c67
const jsonChunk = 0x4e4f534a
const binChunk = 0x004e4942

function invalid(message) {
  return new Error(`Guide pack: ${message}`)
}

function inspectPack(bytes) {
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
  const binaryLength = view.getUint32(binStart, true)
  const embeddedJpeg = image => {
    const at = spec.bufferViews?.[image?.bufferView]
    return image?.uri === undefined && image?.mimeType === 'image/jpeg' && at?.buffer === 0 &&
      Number.isInteger(at.byteOffset) && at.byteOffset >= 0 && Number.isInteger(at.byteLength) && at.byteLength >= 24 &&
      at.byteOffset + at.byteLength <= binaryLength && view.getUint16(binStart + 8 + at.byteOffset) === 0xffd8
  }
  if (spec.asset?.version !== '2.0' || spec.buffers?.length !== 1 ||
    spec.buffers[0].uri !== undefined || spec.buffers[0].byteLength !== binaryLength ||
    !(spec.images?.length > 0) || !spec.images.every(embeddedJpeg) ||
    spec.extensionsRequired?.length ||
    spec.extensionsUsed?.some(extension => extension !== 'KHR_materials_emissive_strength')) {
    throw invalid('unsupported embedded resources')
  }
}

async function admittedBytes(bytes, {god, quality, pins = lock.packs}) {
  if (!(bytes instanceof ArrayBuffer) || bytes.byteLength < 32 || bytes.byteLength > GUIDE_PACK_LIMIT) {
    throw invalid('missing, invalid, or oversized bytes')
  }
  const matches = Object.values(pins).filter(pin => pin.bytes === bytes.byteLength)
  if (!matches.length) throw invalid('unrecognized size')
  if (!globalThis.crypto?.subtle) throw invalid('file verification unavailable')
  const copy = bytes.slice(0)
  const hash = new Uint8Array(await globalThis.crypto.subtle.digest('SHA-256', copy))
  const hex = Array.from(hash, byte => byte.toString(16).padStart(2, '0')).join('')
  const metadata = matches.find(pin => pin.sha256 === hex)
  if (!metadata) throw invalid('unrecognized file hash')
  if (god && metadata.god !== god || quality && metadata.quality !== quality) throw invalid('belongs to another guide or quality')
  inspectPack(copy)
  return {copy, metadata}
}

function disposeTree(tree) {
  const geometries = new Set()
  const materials = new Set()
  const textures = new Set()
  tree?.traverse(node => {
    if (node.geometry) geometries.add(node.geometry)
    node.skeleton?.dispose()                                    // three keeps the bones in a texture of their own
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
 * Open the admitted local pack of one god; slot ({god, quality}) refuses an admitted pack that is somebody else's. Embedded pictures use ImageLoader through
 * TextureLoader so img-src blob: is sufficient even when connect-src is none.
 * Call pose with elapsed seconds for the selected expression; life adds breathing
 * (seconds, 0..1 amount) and walking (strides taken, 0..1 amount) to it. head is
 * the bone to aim a close-up at. act ({name, time, weight}) plays his task (WORK, a loop)
 * or a hand-over (GIVE, TAKE) over the expression; walking still wins. work says when the
 * item does its thing. itemPoint and freeHand answer for the last pose; glow lights the item. An item either belongs to a hand bone or stands
 * upright in the right fist (extras.stands: how high the fist rides on it). dispose owns the loaded GPU resources and
 * removes the guide from its parent. pins: which packs are admitted; the Home Room's own unless a caller brings another reviewed lock.
 */
export async function loadGuidePack(THREE, GLTFLoader, bytes, slot = {}) {
  if (THREE?.REVISION !== '187' || typeof GLTFLoader !== 'function') throw invalid('unsupported loader')
  const {copy, metadata} = await admittedBytes(bytes, slot)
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
  const free = root?.userData.free
  const [head, hand, elbow, wrist] = ['C_Head', 'R_Hand', 'R_LowerArm', free + '_Hand'].map(name => root?.getObjectByName('J_Bip_' + name))
  const items = []
  root?.traverse(node => { if (node.userData.item) items.push(node) })
  const staff = items.find(node => node.userData.stands > 0)
  const bones = face?.skeleton?.bones ?? []
  const wanted = [...GUIDE_CLIPS, ...LIFE_CLIPS, ...ACT_CLIPS]
  const clips = new Map(gltf.animations.map(clip => [clip.name, clip]))
  if (gltf.scene?.children.length !== 1 || root?.userData?.pantheon_id !== metadata.god ||
    root.userData.quality !== metadata.quality || !face?.geometry?.getAttribute('uv') ||
    image?.naturalWidth !== metadata.texturePixels || image?.naturalHeight !== metadata.texturePixels ||
    !face.isSkinnedMesh || !(face.morphTargetInfluences?.length > 0) || !head || !hand || !elbow || !wrist || !items.length || !(root.userData.girth > 0) ||
    clips.size !== wanted.length || gltf.animations.length !== wanted.length ||
    wanted.some(name => !(clips.get(name)?.duration > 0)) || !(root.userData.work?.hit?.length > 0) || items[0].userData.tip?.length !== 3) {
    disposeTree(gltf.scene)
    throw invalid('missing rig, animation, or decoded face texture')
  }

  const mixer = new THREE.AnimationMixer(root)
  THREE.AnimationUtils.makeClipAdditive(clips.get('BREATHE'))   // it is all small turns away from rest, added to any pose
  face.frustumCulled = false                                    // three measures the resting body, not the posed one
  const [breath, stride] = LIFE_CLIPS.map(name => mixer.clipAction(clips.get(name)).play())
  const palm = new THREE.Vector3(), bend = new THREE.Vector3()
  let action = null, doing = null
  let disposed = false
  const set = (act, weight, time) => {
    act.setEffectiveWeight(weight)
    act.time = Number.isFinite(time) ? Math.max(0, time) : 0
  }
  const wrap = (time, length) => ((time % length) + length) % length
  function pose(emotionIndex, seconds = 0, {breathing = 0, breathe = 0, strides = 0, walk = 0, act} = {}) {
    if (disposed) return
    const name = Number.isInteger(emotionIndex) ? GUIDE_CLIPS[emotionIndex] : undefined
    const clip = clips.get(name ?? GUIDE_CLIPS[0])
    if (action?.getClip() !== clip) {
      action?.stop()
      action = mixer.clipAction(clip).reset().play()
    }
    const part = act && ACT_CLIPS.includes(act.name) && act.weight > 0 ? Math.min(1, act.weight) : 0
    const deed = part ? clips.get(act.name) : null
    if ((doing?.getClip() ?? null) !== deed) {
      doing?.stop()
      doing = deed && mixer.clipAction(deed).reset().play()
    }
    if (doing) set(doing, (1 - walk) * part, act.name === 'WORK' ? wrap(act.time, deed.duration) : Math.min(act.time, deed.duration))
    set(action, (1 - walk) * (1 - part), Math.min(seconds, clip.duration))
    set(stride, walk, strides % stride.getClip().duration)
    set(breath, breathe, breathing % breath.getClip().duration)
    mixer.update(0)
    face.morphTargetInfluences.forEach((v, i, all) => { all[i] = Math.min(1, Math.max(0, v)) })   // a blink on half-closed eyes only closes them
    root.updateMatrixWorld(true)
    if (!staff) return
    // A staff stands upright in the fist, its foot on the ground unless it is lifted.
    root.worldToLocal(hand.getWorldPosition(palm))
    root.worldToLocal(elbow.getWorldPosition(bend))
    palm.add(bend.subVectors(palm, bend).setLength(.12))
    const {palm: fist, core} = staff.userData                                        // a hand with fingers says where they close, and where the shaft runs in the item
    if (fist) root.worldToLocal(hand.localToWorld(palm.fromArray(fist)))
    bend.set(core?.[0] ?? 0, staff.userData.stands, core?.[1] ?? 0).applyQuaternion(staff.quaternion)          // at work it tips and turns about the fist
    staff.position.set(palm.x - bend.x, Math.max(0, palm.y - bend.y) + .04 * walk, palm.z - bend.z)
    staff.updateMatrixWorld(true)
  }
  const corners = items.flatMap(node => {
    const {min, max} = new THREE.Box3().setFromBufferAttribute(node.geometry.attributes.position)
    return [0, .25, .5, .75, 1].flatMap(t => [[min.x, min.z], [min.x, max.z], [max.x, min.z], [max.x, max.z]]
      .map(([x, z]) => [node, x, min.y + t * (max.y - min.y), z]))
  })
  // Points that span the god and the item as they are now, each with the radius around it, in room units.
  function* outline(point) {
    const size = root.scale.y
    for (const bone of bones) yield [bone.getWorldPosition(point), root.userData.girth * size]
    for (const [node, x, y, z] of corners) yield [node.localToWorld(point.set(x, y, z)), .04 * size]
  }
  const skin = items[0]?.material
  const unlit = {emissive: skin.emissive.clone(), strength: skin.emissiveIntensity}
  function glow(amount = 0, colour = 0xffffff) {
    if (disposed) return
    skin.emissive.copy(unlit.emissive)
    skin.emissiveIntensity = unlit.strength
    if (!(amount > 0)) return
    skin.emissive.set(colour)
    skin.emissiveIntensity = amount
  }
  const {hit, kind} = root.userData.work
  const itemPoint = point => items[0].localToWorld(point.fromArray(items[0].userData.tip))
  const reach = 1 + .1 / wrist.position.length()               // from the elbow through the wrist to the palm
  const freeHand = point => wrist.parent.localToWorld(point.copy(wrist.position).multiplyScalar(reach))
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
  return {
    root, pose, outline, headPosition: point => head.getWorldPosition(point), dispose,
    work: Object.freeze({hit: Object.freeze([...hit]), kind, duration: clips.get('WORK').duration}), itemPoint, freeHand, glow,
  }
}
