// Himself, seen from outside in Third Person or cast-camera pullback.
// Attached body arms/hands are collapsed away so the player's hands are ALWAYS floating,
// disconnected, and synced 1:1 with the motion-ready floating hand viewmodel!
import {loadGuidePack} from '../../../../scaffold/interface/genesis/spatial/pack.mjs'
import {prepareCitizenPack} from './city-citizens.js'
import {printPack} from './printed-body.js'
import {createMyr5Material} from './myr5-shading.js'

const TALL = .55                                                 // as the people in the streets
const DETACHED_ARM_BONES = [
  'J_Bip_L_UpperArm', 'J_Bip_L_LowerArm', 'J_Bip_L_Hand',
  'J_Bip_R_UpperArm', 'J_Bip_R_LowerArm', 'J_Bip_R_Hand',
]

/** Builds a clean, always-floating disconnected world-space hand for Third Person. */
function createFloatingWorldHand(THREE, sideSign, mats, trackGeo) {
  const root = new THREE.Group()
  root.name = sideSign < 0 ? 'tp-floating-hand-left' : 'tp-floating-hand-right'
  root.userData.floatingHand = true
  root.userData.disconnected = true

  const wrist = new THREE.Group()
  root.add(wrist)

  const cap = new THREE.Mesh(trackGeo(new THREE.SphereGeometry(0.056, 10, 8)), mats.cuff)
  cap.scale.set(1.05, 0.56, 0.72)
  cap.position.set(0, -0.005, 0.068)
  wrist.add(cap)

  const ring = new THREE.Mesh(trackGeo(new THREE.TorusGeometry(0.068, 0.007, 6, 18)), mats.sigil)
  ring.position.set(0, -0.005, 0.062)
  wrist.add(ring)

  const palm = new THREE.Mesh(trackGeo(new THREE.BoxGeometry(0.118, 0.046, 0.128)), mats.hand)
  palm.position.set(0, 0, -0.015)
  wrist.add(palm)

  const fingers = []
  const specs = [
    {x: -sideSign * 0.062, y: -0.006, z: -0.028, l1: 0.046, l2: 0.040, r: 0.015, thumb: true},
    {x: -sideSign * 0.040, y: 0.006, z: -0.076, l1: 0.056, l2: 0.044, r: 0.013},
    {x: -sideSign * 0.012, y: 0.008, z: -0.080, l1: 0.062, l2: 0.048, r: 0.0135},
    {x: sideSign * 0.016, y: 0.006, z: -0.076, l1: 0.056, l2: 0.044, r: 0.013},
    {x: sideSign * 0.042, y: 0.002, z: -0.068, l1: 0.046, l2: 0.036, r: 0.0115},
  ]
  for (let i = 0; i < specs.length; i++) {
    const f = specs[i]
    const mcp = new THREE.Group()
    mcp.position.set(f.x, f.y, f.z)
    wrist.add(mcp)
    const s1 = new THREE.Mesh(trackGeo(new THREE.CylinderGeometry(f.r * 0.88, f.r, f.l1, 7)), mats.hand)
    s1.rotation.x = Math.PI / 2
    s1.position.z = -f.l1 * 0.5
    mcp.add(s1)
    const pip = new THREE.Group()
    pip.position.z = -f.l1
    mcp.add(pip)
    const s2 = new THREE.Mesh(trackGeo(new THREE.CylinderGeometry(f.r * 0.72, f.r * 0.86, f.l2, 7)), mats.hand)
    s2.rotation.x = Math.PI / 2
    s2.position.z = -f.l2 * 0.5
    pip.add(s2)
    fingers.push({mcp, pip, index: i, thumb: Boolean(f.thumb)})
  }

  // Subtle floating spell aura halo when weaving signs
  const spellHalo = new THREE.Mesh(trackGeo(new THREE.TorusGeometry(0.15, 0.006, 6, 28)), mats.sigil)
  spellHalo.position.set(0, 0.02, -0.02)
  spellHalo.visible = false
  wrist.add(spellHalo)

  root.traverse(o => {
    if (o.isMesh) {
      o.castShadow = true
      o.receiveShadow = true
      o.userData.preserveTexture = true
    }
  })

  return {root, wrist, ring, spellHalo, fingers, sideSign, sigilMat: mats.sigil}
}

export function createPlayerBody({THREE, GLTFLoader, bytesOf, createRig, samplePose, scene, cloth, lean = false, id = 'prometheus'}) {
  let pack = null, rig = null, cape = null, move = 'ready', moveAge = 0, t = 0, shown = false
  let armBones = []
  const ownedGeos = [], ownedMats = []
  const trackGeo = g => { ownedGeos.push(g); return g }
  const trackMat = m => { ownedMats.push(m); return m }

  // World-space floating disconnected hands (always available immediately, even before body GLB finishes loading)
  const handsGroup = new THREE.Group()
  handsGroup.name = 'player-floating-hands'
  handsGroup.visible = false
  const handMat = trackMat(createMyr5Material(THREE, {primary: '#d8a98a', finish: 'satin', roughness: 0.62, metalness: 0.05, keyStrength: 0.55, clarity: false, asciiMaterial: 'character'}))
  const cuffMat = trackMat(createMyr5Material(THREE, {primary: '#2c3246', finish: 'matte', roughness: 0.82, metalness: 0.12, keyStrength: 0.48, clarity: false, asciiMaterial: 'character'}))
  const sigilL = trackMat(new THREE.MeshBasicMaterial({color: '#68ff9e', side: THREE.DoubleSide, toneMapped: false}))
  const sigilR = trackMat(new THREE.MeshBasicMaterial({color: '#68ff9e', side: THREE.DoubleSide, toneMapped: false}))
  const floatingHands = {
    left: createFloatingWorldHand(THREE, -1, {hand: handMat, cuff: cuffMat, sigil: sigilL}, trackGeo),
    right: createFloatingWorldHand(THREE, 1, {hand: handMat, cuff: cuffMat, sigil: sigilR}, trackGeo),
  }
  floatingHands.left.root.scale.setScalar(1.65)
  floatingHands.right.root.scale.setScalar(1.65)
  handsGroup.add(floatingHands.left.root, floatingHands.right.root)
  scene.add(handsGroup)

  const qHand = new THREE.Quaternion(), qYaw = new THREE.Quaternion(), vLocal = new THREE.Vector3(), UP = new THREE.Vector3(0, 1, 0)

  const ready = (async () => {
    if (!GLTFLoader || !bytesOf || typeof document === 'undefined') return
    pack = await loadGuidePack(THREE, GLTFLoader, bytesOf('god-' + id), {god: id, quality: 'lean'})
    const root = pack.root; root.scale.multiplyScalar(TALL); root.name = 'player-body'
    prepareCitizenPack(root, lean); printPack(THREE, root, {lean}); rig = createRig(root)
    armBones = DETACHED_ARM_BONES.map(n => root.getObjectByName(n)).filter(Boolean)
    root.visible = false; scene.add(root)
    cape = cloth?.addCape(root, {colour: '#5b34c8'})
  })().catch(() => { pack = null })                              // no body, floating hands still render cleanly

  function detachBodyArms() {
    for (const b of armBones) b.scale.setScalar(0.0001)
  }

  function syncFloatingHands(feet, yaw, pitch = 0, handState = null) {
    handsGroup.position.set(feet.x, feet.y + 1.56, feet.z)
    handsGroup.rotation.set(0, yaw, 0)
    qYaw.setFromAxisAngle(UP, 0)
    for (const side of ['left', 'right']) {
      const h = floatingHands[side], s = h.sideSign, st = handState?.[side]
      if (st) {
        // Mirror viewmodel/motion-mapped local position & quaternion into world space clearly floating beside the player!
        vLocal.set(st.position.x * 1.95, st.position.y * 1.15 + 0.08, st.position.z * 1.05)
        h.root.position.copy(vLocal)
        qHand.set(st.quaternion.x, st.quaternion.y, st.quaternion.z, st.quaternion.w)
        h.root.quaternion.copy(qHand)
        h.wrist.rotation.set(st.wristRotation.x, st.wristRotation.y, st.wristRotation.z)
        h.sigilMat.color.set(st.ringColor || '#68ff9e')
        h.spellHalo.visible = st.ringCount > 0 || st.motionActive
        h.spellHalo.rotation.z = t * (s < 0 ? 1.1 : -1.1)
        const curls = st.fingerCurls || [0.2, 0.2, 0.2, 0.2, 0.2]
        for (const f of h.fingers) {
          const c = curls[f.index] ?? 0.2
          if (f.thumb) {
            f.mcp.rotation.set(-0.25 - c * 0.72, s * (0.38 - c * 0.62), s * (0.35 + c * 0.35))
            f.pip.rotation.set(-c * 0.95, 0, 0)
          } else {
            f.mcp.rotation.set(-c * 1.42, 0, 0)
            f.pip.rotation.set(-c * 1.38, 0, 0)
          }
        }
      } else {
        const bob = Math.sin(t * 2.2 + (s < 0 ? 0 : 1.85)) * 0.05
        h.root.position.set(s * 0.74, -0.06 + bob, -0.52)
        h.root.rotation.set(pitch * 0.4, -s * 0.18, s * 0.08)
        h.spellHalo.visible = false
      }
    }
  }

  return {
    ready,
    floatingHands,
    get loaded() { return true },
    get hasBodyMesh() { return !!pack },
    get shown() { return shown },
    act(name) { move = name; moveAge = 0 },
    /** feet: where he stands. dt is slowed time: he moves as slowly as everything else. */
    show(on, feet, yaw, dt = 0, {walkSpeed = 0, pitch = 0, flying = false, handState = null} = {}) {
      shown = Boolean(on)
      handsGroup.visible = shown
      if (pack) pack.root.visible = shown
      if (!shown) return
      t += dt
      moveAge += dt
      if (pack) {
        pack.root.position.set(feet.x, feet.y, feet.z)
        pack.root.rotation.y = yaw + Math.PI
        const stride = Math.min(1, walkSpeed / 4.2)
        pack.pose(stride, t, {breathing: t, breathe: 1, strides: t * stride * 2.1, walk: stride})
        if (moveAge < 0.95 && move !== 'ready') {
          rig.apply(samplePose(move, Math.min(.85, moveAge / .9)), 1)
        } else if (flying) {
          rig.apply(samplePose('hop', 0.5), 0.7)
        }
        // Always collapse attached arm/hand bones so hands are ONLY the floating disconnected hands!
        detachBodyArms()
      }
      syncFloatingHands(feet, yaw, pitch, handState)
    },
    dispose() {
      cape?.dispose()
      pack?.root.removeFromParent()
      pack?.dispose()
      pack = null
      handsGroup.removeFromParent()
      for (const g of ownedGeos) g.dispose()
      for (const m of ownedMats) m.dispose()
    },
  }
}
