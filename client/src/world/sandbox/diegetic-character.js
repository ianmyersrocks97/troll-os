// Diegetic 3D Character State Machine (Build Guide §4 Step 3 & §5):
// IDLE | RUNNING | WAITING_FOR_USER | DONE, collision-free slot stand-offs, and shared interaction verbs.
// Distinct stylized companion mesh; never alters the purple Trollie HUD mascot.
// Zero external requests, zero em-dashes.

export const CharacterState = Object.freeze({
  IDLE: 'IDLE',
  RUNNING: 'RUNNING',
  WAITING_FOR_USER: 'WAITING_FOR_USER',
  DONE: 'DONE',
})

export const VERB_TO_CLIP = Object.freeze({
  writing_sorting: 'sorting',
  pinning_checking: 'sorting',
  sketching_inspecting: 'sketching',
  tuning_listening: 'typing',
  forging_assembling: 'sketching',
  reading_flipping: 'sorting',
  signaling_talking: 'typing',
  prepping_timing: 'sorting',
  filing_locking: 'typing',
  channeling_tapping: 'channeling',
})

const STATE_HALO_COLOR = Object.freeze({
  IDLE: '#6FF0DA',
  RUNNING: '#FFC27A',
  WAITING_FOR_USER: '#FF6F91',
  DONE: '#8DFF6A',
})

function shortestAngleDiff(from, to) {
  return Math.atan2(Math.sin(to - from), Math.cos(to - from))
}

export function createDiegeticCharacter({
  homePos = {x: 0, y: 0, z: 0},
  moveSpeed = 3.2,
  standOffset = 0.95,
  doneDurationSec = 2.2,
  onStateChange = null,
} = {}) {
  let state = CharacterState.IDLE
  let activeToolId = null
  let activeSlotIndex = null
  let verb = 'channeling_tapping'
  let targetPos = {x: homePos.x, y: homePos.y ?? 0, z: homePos.z}
  let lookAnchor = null
  let position = {x: homePos.x, y: homePos.y ?? 0, z: homePos.z}
  let yaw = 0
  let arrived = true
  let moving = false
  let phase = 0
  let doneRemaining = 0

  function animationClip() {
    if (state === CharacterState.WAITING_FOR_USER) return 'beckoning'
    if (state === CharacterState.DONE) return 'celebrating'
    if (state === CharacterState.RUNNING) return VERB_TO_CLIP[verb] ?? 'channeling'
    return 'ambient_idle'
  }

  function setState(next) {
    if (next !== state) {
      state = next
      onStateChange?.(getState())
    }
  }

  function bindJob({toolId = null, slotIndex = null, anchor = null, verb: nextVerb = 'channeling_tapping', status = CharacterState.RUNNING} = {}) {
    if (!Object.hasOwn(CharacterState, status)) return getState()
    if (status === CharacterState.IDLE || !anchor) {
      activeToolId = null
      activeSlotIndex = null
      verb = 'channeling_tapping'
      lookAnchor = null
      targetPos = {x: homePos.x, y: homePos.y ?? 0, z: homePos.z}
      doneRemaining = 0
      setState(CharacterState.IDLE)
      return getState()
    }

    const ay = anchor.yaw ?? 0
    activeToolId = toolId
    activeSlotIndex = slotIndex
    verb = Object.hasOwn(VERB_TO_CLIP, nextVerb) ? nextVerb : 'channeling_tapping'
    lookAnchor = {x: anchor.x, y: anchor.y ?? 0, z: anchor.z}
    targetPos = {
      x: anchor.x + Math.sin(ay) * standOffset,
      y: anchor.y ?? 0,
      z: anchor.z + Math.cos(ay) * standOffset,
    }
    arrived = Math.hypot(targetPos.x - position.x, targetPos.z - position.z) < 0.08
    doneRemaining = status === CharacterState.DONE ? doneDurationSec : 0
    setState(status)
    return getState()
  }

  function update(dt, {cameraPos = null} = {}) {
    const step = Number.isFinite(dt) && dt > 0 ? Math.min(0.25, dt) : 0
    phase += step * (state === CharacterState.RUNNING ? 3.2 : state === CharacterState.WAITING_FOR_USER ? 4.0 : 1.8)

    if (state === CharacterState.DONE) {
      doneRemaining -= step
      if (doneRemaining <= 0) {
        activeToolId = null
        activeSlotIndex = null
        lookAnchor = null
        targetPos = {x: homePos.x, y: homePos.y ?? 0, z: homePos.z}
        setState(CharacterState.IDLE)
      }
    }

    const dx = targetPos.x - position.x
    const dz = targetPos.z - position.z
    const dist = Math.hypot(dx, dz)

    if (state === CharacterState.WAITING_FOR_USER || state === CharacterState.DONE) {
      moving = false
      arrived = dist < 0.15
    } else if (dist > 0.05) {
      const move = Math.min(dist, moveSpeed * step)
      position = {
        x: position.x + (dx / dist) * move,
        y: position.y + ((targetPos.y ?? 0) - position.y) * Math.min(1, step * 8),
        z: position.z + (dz / dist) * move,
      }
      arrived = dist - move <= 0.05
      moving = !arrived
      const travelYaw = Math.atan2(dx, dz)
      yaw += shortestAngleDiff(yaw, travelYaw) * Math.min(1, step * 9)
    } else {
      moving = false
      arrived = true
    }

    if (state === CharacterState.WAITING_FOR_USER && cameraPos && Number.isFinite(cameraPos.x) && Number.isFinite(cameraPos.z)) {
      const desired = Math.atan2(cameraPos.x - position.x, cameraPos.z - position.z)
      yaw += shortestAngleDiff(yaw, desired) * Math.min(1, step * 10 || 1)
    } else if (state === CharacterState.RUNNING && arrived && lookAnchor) {
      const desired = Math.atan2(lookAnchor.x - position.x, lookAnchor.z - position.z)
      yaw += shortestAngleDiff(yaw, desired) * Math.min(1, step * 10 || 1)
    }

    return getState()
  }

  function getState() {
    return Object.freeze({
      state,
      activeToolId,
      activeSlotIndex,
      verb,
      animationClip: animationClip(),
      position: Object.freeze({x: position.x, y: position.y, z: position.z}),
      yaw,
      arrived,
      moving,
      phase,
    })
  }

  return {bindJob, update, getState}
}

export function createDiegeticCharacterMesh({THREE, scene, origin = {x: 32, y: 4, z: 32}, lean = false}) {
  const root = new THREE.Group()
  root.name = 'sandbox-diegetic-companion'
  root.position.set(origin.x, origin.y, origin.z)

  const bodyMat = new THREE.MeshStandardMaterial({color: '#2A7A7B', roughness: 0.48, metalness: 0.15})
  const trimMat = new THREE.MeshStandardMaterial({color: '#FFC27A', roughness: 0.35, metalness: 0.3})
  const haloMat = new THREE.MeshBasicMaterial({color: STATE_HALO_COLOR.IDLE, transparent: true, opacity: 0.72, side: THREE.DoubleSide})

  const makeMesh = (geo, mat, y) => {
    const m = new THREE.Mesh(geo, mat)
    m.position.y = y
    m.castShadow = !lean
    return m
  }

  const torso = makeMesh(new THREE.BoxGeometry(0.42, 0.56, 0.28), bodyMat, 0.76)
  const head = makeMesh(new THREE.SphereGeometry(0.2, 12, 10), trimMat, 1.24)
  const leftArm = makeMesh(new THREE.BoxGeometry(0.14, 0.42, 0.14), bodyMat, 0.78)
  leftArm.position.x = -0.3
  const rightArm = makeMesh(new THREE.BoxGeometry(0.14, 0.42, 0.14), bodyMat, 0.78)
  rightArm.position.x = 0.3
  const leftLeg = makeMesh(new THREE.BoxGeometry(0.16, 0.44, 0.16), bodyMat, 0.22)
  leftLeg.position.x = -0.12
  const rightLeg = makeMesh(new THREE.BoxGeometry(0.16, 0.44, 0.16), bodyMat, 0.22)
  rightLeg.position.x = 0.12
  const halo = makeMesh(new THREE.TorusGeometry(0.32, 0.03, 8, 20), haloMat, 1.56)
  halo.rotation.x = Math.PI / 2

  root.add(torso, head, leftArm, rightArm, leftLeg, rightLeg, halo)
  scene?.add?.(root)

  function sync(charState) {
    if (!charState) return
    root.position.set(charState.position.x, charState.position.y ?? origin.y, charState.position.z)
    root.rotation.y = charState.yaw ?? 0
    haloMat.color?.set?.(STATE_HALO_COLOR[charState.state] ?? STATE_HALO_COLOR.IDLE)
    const swing = charState.moving ? Math.sin(charState.phase * 2) * 0.45 : 0
    leftLeg.rotation.x = swing
    rightLeg.rotation.x = -swing
    if (charState.animationClip === 'beckoning') {
      rightArm.rotation.x = -2.2 + Math.sin(charState.phase * 2) * 0.3
      leftArm.rotation.x = 0
    } else if (charState.animationClip === 'celebrating') {
      leftArm.rotation.x = -2.6
      rightArm.rotation.x = -2.6
    } else if (charState.state === CharacterState.RUNNING && charState.arrived) {
      leftArm.rotation.x = -0.8 + Math.sin(charState.phase * 2.5) * 0.35
      rightArm.rotation.x = -0.8 - Math.sin(charState.phase * 2.5) * 0.35
    } else {
      leftArm.rotation.x = -swing
      rightArm.rotation.x = swing
    }
  }

  function dispose() {
    root.parent?.remove?.(root)
    const seenGeo = new Set()
    const seenMat = new Set()
    root.traverse?.(node => {
      if (node.geometry && !seenGeo.has(node.geometry)) { seenGeo.add(node.geometry); node.geometry.dispose?.() }
      if (node.material && !seenMat.has(node.material)) { seenMat.add(node.material); node.material.dispose?.() }
    })
  }

  return {root, sync, dispose}
}
