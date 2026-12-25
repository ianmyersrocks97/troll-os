import * as THREE from 'three'
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js'

export const RIG_BONES = Object.freeze(['Root', 'Hips', 'Spine', 'Chest', 'Head', 'LeftHand', 'RightHand'])

/**
 * Builds a clean, shadow-casting humanoid dummy rig whose named bone hierarchy
 * matches the baked .glb skeletal clips (Root -> Hips -> Spine -> Chest -> Head/Hands).
 */
export function createDummyHeroRig() {
  const rigRoot = new THREE.Group()
  rigRoot.name = 'HexGenieHeroRig'

  const rootBone = new THREE.Bone()
  rootBone.name = 'Root'
  rootBone.position.set(0, 0, 0)

  const hips = new THREE.Bone()
  hips.name = 'Hips'
  hips.position.set(0, 0.95, 0)
  rootBone.add(hips)

  const spine = new THREE.Bone()
  spine.name = 'Spine'
  spine.position.set(0, 0.3, 0)
  hips.add(spine)

  const chest = new THREE.Bone()
  chest.name = 'Chest'
  chest.position.set(0, 0.35, 0)
  spine.add(chest)

  const head = new THREE.Bone()
  head.name = 'Head'
  head.position.set(0, 0.32, 0)
  chest.add(head)

  const leftHand = new THREE.Bone()
  leftHand.name = 'LeftHand'
  leftHand.position.set(-0.55, -0.05, 0.25)
  chest.add(leftHand)

  const rightHand = new THREE.Bone()
  rightHand.name = 'RightHand'
  rightHand.position.set(0.55, -0.05, 0.25)
  chest.add(rightHand)

  const armorMat = new THREE.MeshStandardMaterial({
    color: 0x3b82f6,
    metalness: 0.45,
    roughness: 0.32,
  })
  const trimMat = new THREE.MeshStandardMaterial({
    color: 0xe2e8f0,
    metalness: 0.65,
    roughness: 0.22,
  })
  const visorMat = new THREE.MeshStandardMaterial({
    color: 0x38bdf8,
    emissive: 0x0ea5e9,
    emissiveIntensity: 0.8,
    roughness: 0.15,
  })

  const pelvisMesh = new THREE.Mesh(new THREE.BoxGeometry(0.42, 0.24, 0.26), armorMat)
  pelvisMesh.castShadow = true
  hips.add(pelvisMesh)

  const legGeo = new THREE.CapsuleGeometry(0.11, 0.58, 6, 10)
  const leftLeg = new THREE.Mesh(legGeo, trimMat)
  leftLeg.position.set(-0.15, -0.45, 0)
  leftLeg.castShadow = true
  const rightLeg = new THREE.Mesh(legGeo, trimMat)
  rightLeg.position.set(0.15, -0.45, 0)
  rightLeg.castShadow = true
  hips.add(leftLeg, rightLeg)

  const torsoMesh = new THREE.Mesh(new THREE.BoxGeometry(0.52, 0.54, 0.3), armorMat)
  torsoMesh.position.set(0, 0.15, 0)
  torsoMesh.castShadow = true
  spine.add(torsoMesh)

  const coreBadge = new THREE.Mesh(new THREE.OctahedronGeometry(0.11, 0), visorMat)
  coreBadge.position.set(0, 0.04, 0.17)
  chest.add(coreBadge)

  const headMesh = new THREE.Mesh(new THREE.SphereGeometry(0.19, 16, 14), trimMat)
  headMesh.castShadow = true
  const visorMesh = new THREE.Mesh(new THREE.BoxGeometry(0.24, 0.07, 0.12), visorMat)
  visorMesh.position.set(0, 0.02, 0.14)
  head.add(headMesh, visorMesh)

  const handGeo = new THREE.SphereGeometry(0.12, 12, 10)
  const leftHandMesh = new THREE.Mesh(handGeo, visorMat)
  leftHandMesh.castShadow = true
  leftHand.add(leftHandMesh)

  const rightHandMesh = new THREE.Mesh(handGeo, visorMat)
  rightHandMesh.castShadow = true
  rightHand.add(rightHandMesh)

  rigRoot.add(rootBone)

  const bones = {
    Root: rootBone,
    Hips: hips,
    Spine: spine,
    Chest: chest,
    Head: head,
    LeftHand: leftHand,
    RightHand: rightHand,
  }

  return {
    root: rigRoot,
    bones,
    materials: [armorMat, trimMat, visorMat],
  }
}

function buildIdleClip() {
  const times = [0, 1.0, 2.0]
  const hipsPos = new THREE.VectorKeyframeTrack('Hips.position', times, [0, 0.95, 0, 0, 0.99, 0, 0, 0.95, 0])
  const chestRot = new THREE.QuaternionKeyframeTrack(
    'Chest.quaternion',
    times,
    [
      ...new THREE.Quaternion().setFromEuler(new THREE.Euler(0, 0, 0)).toArray(),
      ...new THREE.Quaternion().setFromEuler(new THREE.Euler(0.04, 0, 0)).toArray(),
      ...new THREE.Quaternion().setFromEuler(new THREE.Euler(0, 0, 0)).toArray(),
    ],
  )
  return new THREE.AnimationClip('idle_stance', 2.0, [hipsPos, chestRot])
}

function buildProceduralFallbackClip(abilityId, durationSec = 1.2) {
  const mid = durationSec * 0.4
  const end = durationSec
  const times = [0, mid, end]
  const q0 = new THREE.Quaternion()
  const qAction = new THREE.Quaternion()

  if (abilityId === 'street_shockwave_slam') {
    qAction.setFromEuler(new THREE.Euler(0.55, 0, 0))
    return new THREE.AnimationClip(abilityId, end, [
      new THREE.VectorKeyframeTrack('Hips.position', times, [0, 0.95, 0, 0, 0.55, 0.25, 0, 0.95, 0]),
      new THREE.QuaternionKeyframeTrack('Spine.quaternion', times, [...q0.toArray(), ...qAction.toArray(), ...q0.toArray()]),
    ])
  }
  if (abilityId === 'elemental_fireball') {
    qAction.setFromEuler(new THREE.Euler(-0.3, -0.45, 0))
    return new THREE.AnimationClip(abilityId, end, [
      new THREE.VectorKeyframeTrack('RightHand.position', times, [0.55, -0.05, 0.25, 0.35, 0.15, 0.95, 0.55, -0.05, 0.25]),
      new THREE.QuaternionKeyframeTrack('Chest.quaternion', times, [...q0.toArray(), ...qAction.toArray(), ...q0.toArray()]),
    ])
  }
  if (abilityId === 'cosmic_flight_dash') {
    qAction.setFromEuler(new THREE.Euler(-0.42, 0, 0))
    return new THREE.AnimationClip(abilityId, end, [
      new THREE.VectorKeyframeTrack('Hips.position', times, [0, 0.95, 0, 0, 2.15, -0.3, 0, 0.95, 0]),
      new THREE.QuaternionKeyframeTrack('Spine.quaternion', times, [...q0.toArray(), ...qAction.toArray(), ...q0.toArray()]),
    ])
  }
  // Tier 4: kaiju_atomic_beam
  qAction.setFromEuler(new THREE.Euler(-0.28, 0, 0))
  return new THREE.AnimationClip(abilityId, end, [
    new THREE.VectorKeyframeTrack('Head.position', times, [0, 0.32, 0, 0, 0.42, 0.18, 0, 0.32, 0]),
    new THREE.QuaternionKeyframeTrack('Chest.quaternion', times, [...q0.toArray(), ...qAction.toArray(), ...q0.toArray()]),
  ])
}

/**
 * MotionController: loads baked .glb skeletal animation clips (offline Kimodo
 * or procedural glTF baker) and cross-fades them cleanly on the player rig via
 * THREE.AnimationMixer.
 */
export class MotionController {
  constructor(rig, { loader = null } = {}) {
    if (!rig?.root) {
      throw new Error('MotionController requires a rig with a root Object3D')
    }
    this.rig = rig
    this.mixer = new THREE.AnimationMixer(rig.root)
    this._loader = loader || new GLTFLoader()
    this._clips = new Map()
    this._clipsByUrl = new Map()
    this._clipSources = new Map()
    this._activeAction = null
    this._activeId = 'idle'

    const idle = buildIdleClip()
    this._clips.set('idle', idle)
    this._clipSources.set('idle', 'builtin')
    this._idleAction = this.mixer.clipAction(idle)
    this._idleAction.setLoop(THREE.LoopRepeat, Infinity)
    this._idleAction.play()
    this._activeAction = this._idleAction

    this._onFinished = event => {
      if (event.action && event.action === this._activeAction && event.action !== this._idleAction) {
        this.returnToIdle(0.18)
      }
    }
    this.mixer.addEventListener('finished', this._onFinished)
  }

  async preloadClip(abilityId, clipUrl, durationMs = 1200) {
    if (!abilityId) return null
    if (this._clips.has(abilityId)) {
      return { clip: this._clips.get(abilityId), source: this._clipSources.get(abilityId) }
    }

    if (clipUrl && this._clipsByUrl.has(clipUrl)) {
      const reused = this._clipsByUrl.get(clipUrl)
      this._clips.set(abilityId, reused)
      this._clipSources.set(abilityId, 'glb')
      return { clip: reused, source: 'glb' }
    }

    if (clipUrl && typeof this._loader.loadAsync === 'function') {
      try {
        const gltf = await this._loader.loadAsync(clipUrl)
        const baked = Array.isArray(gltf?.animations) && gltf.animations.length > 0 ? gltf.animations[0] : null
        if (baked) {
          this._clips.set(abilityId, baked)
          this._clipsByUrl.set(clipUrl, baked)
          this._clipSources.set(abilityId, 'glb')
          return { clip: baked, source: 'glb' }
        }
      } catch {
        // Graceful fallback when running without HTTP asset server or missing clip
      }
    }

    const fallback = buildProceduralFallbackClip(abilityId, Math.max(0.4, durationMs / 1000))
    this._clips.set(abilityId, fallback)
    this._clipSources.set(abilityId, 'procedural_fallback')
    return { clip: fallback, source: 'procedural_fallback' }
  }

  play(abilityId, { blendInMs = 150, loop = false, clipUrl = null } = {}) {
    let clip = this._clips.get(abilityId)
    if (!clip && clipUrl && this._clipsByUrl.has(clipUrl)) {
      clip = this._clipsByUrl.get(clipUrl)
      this._clips.set(abilityId, clip)
      this._clipSources.set(abilityId, 'glb')
    }
    if (!clip) {
      clip = buildProceduralFallbackClip(abilityId)
      this._clips.set(abilityId, clip)
      this._clipSources.set(abilityId, 'procedural_fallback')
    }

    const nextAction = this.mixer.clipAction(clip)
    const fadeSec = Math.max(0.02, (Number(blendInMs) || 150) / 1000)

    nextAction.enabled = true
    nextAction.reset()
    nextAction.setEffectiveTimeScale(1)
    nextAction.setEffectiveWeight(1)
    if (loop) {
      nextAction.setLoop(THREE.LoopRepeat, Infinity)
      nextAction.clampWhenFinished = false
    } else {
      nextAction.setLoop(THREE.LoopOnce, 1)
      nextAction.clampWhenFinished = true
    }

    if (this._activeAction && this._activeAction !== nextAction) {
      this._activeAction.crossFadeTo(nextAction, fadeSec, false)
    } else {
      nextAction.fadeIn(fadeSec)
    }
    nextAction.play()

    this._activeAction = nextAction
    this._activeId = abilityId
    return {
      abilityId,
      clipName: clip.name,
      source: this._clipSources.get(abilityId) || 'unknown',
      durationSec: clip.duration,
    }
  }

  returnToIdle(fadeSec = 0.2) {
    if (!this._idleAction) return
    this._idleAction.enabled = true
    this._idleAction.reset()
    this._idleAction.setEffectiveWeight(1)
    this._idleAction.play()
    if (this._activeAction && this._activeAction !== this._idleAction) {
      this._activeAction.crossFadeTo(this._idleAction, fadeSec, false)
    }
    this._activeAction = this._idleAction
    this._activeId = 'idle'
  }

  getBoneWorldPosition(boneName, target = new THREE.Vector3()) {
    const bone = this.rig.bones?.[boneName] || this.rig.bones?.Root || this.rig.root
    bone.updateWorldMatrix(true, false)
    return bone.getWorldPosition(target)
  }

  getClipSource(abilityId) {
    return this._clipSources.get(abilityId) || null
  }

  get cachedClipCount() {
    return this._clips.size
  }

  evictDynamicClip(abilityId) {
    if (!abilityId || abilityId === 'idle') return
    const clip = this._clips.get(abilityId)
    if (!clip) return
    const shared = this._isClipShared(clip, abilityId)
    const action = this.mixer.existingAction(clip)
    if (!shared && action && action === this._activeAction) return
    if (!shared && action) {
      this.mixer.uncacheClip(clip)
    }
    this._clips.delete(abilityId)
    this._clipSources.delete(abilityId)
  }

  _isClipShared(clip, excludeKey) {
    for (const [k, v] of this._clips.entries()) {
      if (k !== excludeKey && v === clip) return true
    }
    return false
  }

  update(deltaSec) {
    const dt = Math.min(0.1, Math.max(0, Number(deltaSec) || 0))
    this.mixer.update(dt)
  }

  dispose() {
    this.mixer.removeEventListener('finished', this._onFinished)
    this.mixer.stopAllAction()
    this._clips.clear()
    this._clipsByUrl.clear()
    this._clipSources.clear()
  }
}
