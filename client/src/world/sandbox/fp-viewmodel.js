// Skyrim-Style Dual First-Person Viewmodel Hands + Doctor Strange Time-Stone Concentric Spell Rings.
// - Rendered in a dedicated depth-cleared overlay scene at fixed 60 deg FOV -> zero wall/citizen clipping!
// - Hands use untextured PBR in the clean overlay with static freeze-frame poses +
//   zero-VRAM procedural dual-frequency idle sway (offset L/R phases), walk bob, damped head-lean/turn lag,
//   120 ms confirmation pop, GTA 1-2-3 punch combo & defensive guard.
// - Time-Stone rings and factor symbols use solid geometry in the hand overlay.
import {blowPose, guardOf, counter, CONTACT} from './arm-moves.js'
import {SIGN_CATALOG} from '../../input/handSigns.js'
import {createHandMotionMapper} from '../../input/handMotionMapper.js'
import {createMyr5Material} from './myr5-shading.js'
import {wearHands} from './player-hands.js'

export const FACTOR_SYMBOL_SHAPES = Object.freeze({
  elem_fire_t1: 'triangle_up',     // Fire Element (alchemical upward flame)
  elem_water_t1: 'triangle_down',  // Water Element (alchemical downward wave)
  elem_lightning_t1: 'bolt',       // Lightning Element (jagged bolt)
  elem_void_t1: 'eclipse',         // Void / Damage (hollow singularity ring)
  cast_cleave_t1: 'cross_blade',   // Casting / Slash (twin crossed blades)
  cast_blue_t1: 'vortex',          // Movement / Pull (converging spiral arc)
  cast_breaker_t1: 'diamond_ward', // Protection / Ward (shield diamond)
  cast_sky_t1: 'triangle_up',      // Flight & Fist
  cast_domain_t1: 'hex_eye',       // Illusion / Domain (Eye of Agamotto hexagram)
  fist_guard: 'octagon_fist',      // Melee Guard sigil
})

export const MAX_RING_SEQUENCE = 8

/** Builds a crisp, pure-geometry 3D symbol for a spell factor/variable (zero textures). */
export function buildFactorSymbolMesh(THREE, signId, mat, trackGeo) {
  const g = new THREE.Group()
  g.name = `factor-sym:${signId}`
  const shape = FACTOR_SYMBOL_SHAPES[signId] ?? 'diamond_ward'
  const addBar = (w, h, d, x = 0, y = 0, z = 0, rz = 0) => {
    const m = new THREE.Mesh(trackGeo(new THREE.BoxGeometry(w, h, d)), mat)
    m.position.set(x, y, z)
    m.rotation.z = rz
    g.add(m)
    return m
  }

  // Small halo medallion framing every symbol on the Time-Stone ring
  const badge = new THREE.Mesh(trackGeo(new THREE.TorusGeometry(0.030, 0.0032, 6, 16)), mat)
  g.add(badge)

  switch (shape) {
    case 'triangle_up': {
      // Alchemical Fire △ + inner ember
      const tri = new THREE.Mesh(trackGeo(new THREE.TorusGeometry(0.018, 0.0035, 5, 3)), mat)
      tri.rotation.z = Math.PI / 2
      const core = new THREE.Mesh(trackGeo(new THREE.OctahedronGeometry(0.006, 0)), mat)
      g.add(tri, core)
      break
    }
    case 'triangle_down': {
      // Alchemical Water ▽ + wave bar
      const tri = new THREE.Mesh(trackGeo(new THREE.TorusGeometry(0.018, 0.0035, 5, 3)), mat)
      tri.rotation.z = -Math.PI / 2
      addBar(0.022, 0.004, 0.004, 0, 0.002, 0)
      g.add(tri)
      break
    }
    case 'bolt': {
      // Lightning ⚡ zig-zag
      addBar(0.005, 0.020, 0.004, 0.003, 0.008, 0, -0.52)
      addBar(0.016, 0.0045, 0.004, 0.0, 0.0, 0, 0.12)
      addBar(0.005, 0.020, 0.004, -0.003, -0.008, 0, -0.52)
      break
    }
    case 'eclipse': {
      // Hollow Void ◎ + crosshair
      const inner = new THREE.Mesh(trackGeo(new THREE.TorusGeometry(0.014, 0.0038, 6, 14)), mat)
      const dot = new THREE.Mesh(trackGeo(new THREE.SphereGeometry(0.006, 8, 6)), mat)
      addBar(0.036, 0.003, 0.003, 0, 0, 0)
      g.add(inner, dot)
      break
    }
    case 'cross_blade': {
      // Cleave ✕ twin blades
      addBar(0.036, 0.0045, 0.004, 0, 0, 0, Math.PI / 4)
      addBar(0.036, 0.0045, 0.004, 0, 0, 0, -Math.PI / 4)
      break
    }
    case 'vortex': {
      // Movement / Blue Pull spiral arcs
      const arc1 = new THREE.Mesh(trackGeo(new THREE.TorusGeometry(0.016, 0.0035, 5, 10, Math.PI * 1.35)), mat)
      const arc2 = new THREE.Mesh(trackGeo(new THREE.TorusGeometry(0.009, 0.0032, 5, 10, Math.PI * 1.35)), mat)
      arc2.rotation.z = Math.PI
      g.add(arc1, arc2)
      break
    }
    case 'hex_eye': {
      // Eye of Agamotto / Domain ✡ twin triangles + center eye
      const t1 = new THREE.Mesh(trackGeo(new THREE.TorusGeometry(0.019, 0.003, 5, 3)), mat)
      t1.rotation.z = Math.PI / 2
      const t2 = new THREE.Mesh(trackGeo(new THREE.TorusGeometry(0.019, 0.003, 5, 3)), mat)
      t2.rotation.z = -Math.PI / 2
      const eye = new THREE.Mesh(trackGeo(new THREE.OctahedronGeometry(0.0065, 0)), mat)
      g.add(t1, t2, eye)
      break
    }
    case 'diamond_ward':
    default: {
      // Protection ◇ shield diamond + vertical spine
      const dia = new THREE.Mesh(trackGeo(new THREE.TorusGeometry(0.018, 0.0035, 5, 4)), mat)
      addBar(0.004, 0.026, 0.004, 0, 0, 0)
      g.add(dia)
      break
    }
  }
  return g
}

/**
 * Builds the Doctor Strange Time-Stone concentric rotating spell rings around one hand.
 */
function createTimeStoneRingRig(THREE, trackGeo, trackMat) {
  const root = new THREE.Group()
  root.name = 'timestone-spell-rings'
  // Coaxial around the hand/forearm facing outward toward camera & forward cast plane
  root.position.set(0, 0.03, -0.02)
  root.rotation.set(0.18, 0, 0)

  const makeRingMat = hex => {
    const m = lineMaterial(THREE, hex)
    trackMat(m)
    return m
  }
  // Time-Stone emerald-gold signature palette (dynamically tinted toward active spell element!)
  const ringMatA = makeRingMat('#68ff9e') // luminous Time-Stone emerald
  const ringMatB = makeRingMat('#ffd56b') // sacred gold geometric frame
  const symMatPool = new Map()
  const getSymMat = hex => {
    const key = String(hex || '#68ff9e').toLowerCase()
    if (!symMatPool.has(key)) symMatPool.set(key, makeRingMat(key))
    return symMatPool.get(key)
  }

  // --- Ring 1: Inner Core Circle + Inscribed Rotating Sacred Square + 12 Ticks (active at length >= 1)
  const ring1 = new THREE.Group()
  ring1.add(new THREE.Mesh(trackGeo(new THREE.TorusGeometry(0.145, 0.0048, 8, 40)), ringMatA))
  ring1.add(new THREE.Mesh(trackGeo(new THREE.TorusGeometry(0.128, 0.0026, 6, 4)), ringMatB)) // inscribed square
  const tickGeo = trackGeo(new THREE.BoxGeometry(0.0032, 0.014, 0.003))
  for (let i = 0; i < 12; i++) {
    const a = (i / 12) * Math.PI * 2
    const t = new THREE.Mesh(tickGeo, ringMatB)
    t.position.set(Math.cos(a) * 0.136, Math.sin(a) * 0.136, 0)
    t.rotation.z = a + Math.PI / 2
    ring1.add(t)
  }
  root.add(ring1)

  // --- Ring 2: Middle Counter-Rotating Mandala Circle + Inscribed Diamond Square (unfurls at length >= 2)
  const ring2 = new THREE.Group()
  ring2.add(new THREE.Mesh(trackGeo(new THREE.TorusGeometry(0.205, 0.0044, 8, 48)), ringMatB))
  const sq2 = new THREE.Mesh(trackGeo(new THREE.TorusGeometry(0.184, 0.0028, 6, 4)), ringMatA)
  sq2.rotation.z = Math.PI / 4
  ring2.add(sq2)
  for (let i = 0; i < 16; i++) {
    const a = (i / 16) * Math.PI * 2
    const dash = new THREE.Mesh(trackGeo(new THREE.BoxGeometry(0.014, 0.0032, 0.003)), ringMatA)
    dash.position.set(Math.cos(a) * 0.194, Math.sin(a) * 0.194, 0)
    dash.rotation.z = a + Math.PI / 2
    ring2.add(dash)
  }
  root.add(ring2)

  // --- Ring 3: Outer Grand Time-Stone Halo + Hexagram Star (unfurls at length >= 4)
  const ring3 = new THREE.Group()
  ring3.add(new THREE.Mesh(trackGeo(new THREE.TorusGeometry(0.265, 0.0042, 8, 56)), ringMatA))
  const hex1 = new THREE.Mesh(trackGeo(new THREE.TorusGeometry(0.242, 0.0026, 6, 3)), ringMatB)
  hex1.rotation.z = Math.PI / 2
  const hex2 = new THREE.Mesh(trackGeo(new THREE.TorusGeometry(0.242, 0.0026, 6, 3)), ringMatB)
  hex2.rotation.z = -Math.PI / 2
  ring3.add(hex1, hex2)
  root.add(ring3)

  // --- Growing Orbital Sequence Layer: holds the little factor symbols + connecting chords around the rings!
  const symbolOrbit = new THREE.Group()
  root.add(symbolOrbit)

  const sequence = [] // [{signId, color}]
  let ownedSeqGeos = []
  let openScale = 0
  let targetScale = 0
  let flare = 0

  function rebuildSequenceOrbit() {
    while (symbolOrbit.children.length) symbolOrbit.remove(symbolOrbit.children[0])
    for (const g of ownedSeqGeos) g.dispose()
    ownedSeqGeos = []
    const seqTrack = g => { ownedSeqGeos.push(g); return g }

    const n = sequence.length
    if (!n) return
    // Growing arc around the Time-Stone rings: each added factor extends the chain around the hand!
    const stepAngle = Math.min((Math.PI * 2) / Math.max(n, 4), Math.PI / 2.6)
    const startAngle = Math.PI * 0.5 - ((n - 1) * stepAngle) * 0.5
    const positions = []

    for (let i = 0; i < n; i++) {
      const item = sequence[i]
      // Inner ring for first 3 symbols, middle ring for 4..5, outer ring expansion for 6..8!
      const radius = n <= 2 ? 0.175 : i < 4 ? 0.175 : 0.235
      const ang = startAngle + i * stepAngle
      const x = Math.cos(ang) * radius
      const y = Math.sin(ang) * radius
      positions.push([x, y])

      const symMat = getSymMat(item.color)
      const sym = buildFactorSymbolMesh(THREE, item.signId, symMat, seqTrack)
      sym.position.set(x, y, 0.008)
      sym.scale.setScalar(1.08)
      symbolOrbit.add(sym)

      // Glowing chord connecting consecutive chained factors along the ring!
      if (i > 0) {
        const [px, py] = positions[i - 1]
        const dx = x - px, dy = y - py
        const len = Math.hypot(dx, dy)
        if (len > 0.01) {
          const chord = new THREE.Mesh(seqTrack(new THREE.BoxGeometry(len, 0.0038, 0.003)), ringMatB)
          chord.position.set((px + x) * 0.5, (py + y) * 0.5, 0.004)
          chord.rotation.z = Math.atan2(dy, dx)
          symbolOrbit.add(chord)
        }
      }
    }
  }

  function syncColors() {
    if (!sequence.length) return
    const latest = sequence[sequence.length - 1]
    const emerald = new THREE.Color('#68ff9e')
    const spellCol = new THREE.Color(latest.color || '#68ff9e')
    // Preserve unmistakable Doctor Strange Time-Stone emerald-gold glow blended with the active element
    ringMatA.color.copy(emerald).lerp(spellCol, 0.48)
    ringMatB.color.set('#ffd56b').lerp(spellCol, 0.22)
  }

  return {
    root,
    sequence,
    pushFactor(signId) {
      const spec = SIGN_CATALOG[signId]
      if (!spec || signId === 'idle_open') return sequence.length
      if (sequence.length >= MAX_RING_SEQUENCE) sequence.shift()
      sequence.push({signId, label: spec.label, variable: spec.spell_variable, color: spec.color})
      syncColors()
      rebuildSequenceOrbit()
      targetScale = 1
      flare = 1
      return sequence.length
    },
    setSequence(signIds = []) {
      sequence.length = 0
      for (const id of signIds.slice(-MAX_RING_SEQUENCE)) {
        const spec = SIGN_CATALOG[id]
        if (spec && id !== 'idle_open') sequence.push({signId: id, label: spec.label, variable: spec.spell_variable, color: spec.color})
      }
      syncColors()
      rebuildSequenceOrbit()
      targetScale = sequence.length > 0 ? 1 : 0
      if (sequence.length > 0) flare = 0.85
    },
    clear() {
      sequence.length = 0
      rebuildSequenceOrbit()
      targetScale = 0
    },
    triggerCastFlare() {
      flare = 1.4
    },
    /** hidden: his hand has something; what he had signed is there again afterwards. */
    update(dt, time, hidden = false) {
      const n = sequence.length
      targetScale = n > 0 && !hidden ? 1 : 0
      openScale += (targetScale - openScale) * Math.min(1, dt * 12)
      flare = Math.max(0, flare - dt * 3.2)

      root.visible = openScale > 0.02
      if (!root.visible) return

      const pulse = 1 + flare * 0.24
      root.scale.setScalar(openScale * pulse)

      // Concentric Doctor Strange counter-rotations
      ring1.rotation.z = time * 0.85
      ring2.visible = n >= 2
      ring2.scale.setScalar(n >= 2 ? Math.min(1, openScale * 1.05) : 0.01)
      ring2.rotation.z = -time * 0.62

      ring3.visible = n >= 4
      ring3.scale.setScalar(n >= 4 ? Math.min(1, openScale * 1.08) : 0.01)
      ring3.rotation.z = time * 0.44

      // Keep orbital symbol chain slowly rotating while each individual symbol stays upright & legible!
      symbolOrbit.rotation.z = Math.sin(time * 0.55) * 0.14
      for (const child of symbolOrbit.children) {
        if (child.name?.startsWith('factor-sym:')) {
          child.rotation.z = -symbolOrbit.rotation.z
        }
      }
    },
    dispose() {
      for (const g of ownedSeqGeos) g.dispose()
      ownedSeqGeos = []
    },
  }
}

/** Solid world-space light geometry, covered by the hand overlay. */
function lineMaterial(THREE, hex) {
  const material = new THREE.MeshBasicMaterial({color: hex, side: THREE.DoubleSide, toneMapped: false})
  material.userData.preserveTexture = true
  return material
}

function protectHand(root) {
  root.traverse(mesh => {
    if (!mesh.isMesh) return
    mesh.userData.preserveTexture = true
    if (mesh.material.userData.asciiMaterialKind) mesh.material.userData.gridSymbols = true
  })
}

/** Builds one sculpted untextured always-floating articulated hand (5 multi-joint fingers, zero forearm/sleeve, motion-ready). */
function buildArticulatedHand(THREE, sideSign, mats, trackGeo) {
  const root = new THREE.Group()
  root.name = sideSign < 0 ? 'fp-hand-left' : 'fp-hand-right'
  root.userData.floatingHand = true
  root.userData.disconnected = true

  const wrist = new THREE.Group()
  root.add(wrist)

  // Invisible stub kept only for backwards-compatible property shape; hands are always floating and never connected to an arm.
  const forearm = new THREE.Group()
  forearm.name = 'floating-wrist-anchor'
  forearm.visible = false
  wrist.add(forearm)

  // Clean rounded wrist cap & floating arcane cuff ring (no sleeve or forearm extending off-screen)
  const wristCap = new THREE.Mesh(trackGeo(new THREE.SphereGeometry(0.052, 12, 8)), mats.sleeve)
  wristCap.scale.set(1.08, 0.56, 0.72)
  wristCap.position.set(0, -0.006, 0.068)
  wrist.add(wristCap)

  const cuff = new THREE.Mesh(trackGeo(new THREE.TorusGeometry(0.058, 0.009, 8, 18)), mats.metal)
  cuff.position.set(0, -0.006, 0.072)
  wrist.add(cuff)

  // Subtle glowing arcane wrist ring (pulses on 120 ms confirmation pop & active motion tracking!)
  const sigilRing = new THREE.Mesh(trackGeo(new THREE.TorusGeometry(0.068, 0.0055, 6, 20)), mats.sigil)
  sigilRing.position.set(0, -0.006, 0.062)
  wrist.add(sigilRing)

  // Sculpted untextured palm & knuckle ridge
  const palm = new THREE.Mesh(trackGeo(new THREE.BoxGeometry(0.115, 0.044, 0.125)), mats.hand)
  palm.position.set(0, 0, -0.015)
  wrist.add(palm)

  const knuckleBar = new THREE.Mesh(trackGeo(new THREE.CylinderGeometry(0.022, 0.022, 0.112, 8)), mats.metal)
  knuckleBar.rotation.z = Math.PI / 2
  knuckleBar.position.set(0, 0.006, -0.074)
  wrist.add(knuckleBar)

  // 5 Articulated Fingers: [thumb, index, middle, ring, pinky], each with MCP + PIP joints for crystal-clear hand-sign poses!
  const fingers = []
  const fingerSpecs = [
    // Thumb sits on inner side (-sideSign)
    {name: 'thumb', x: -sideSign * 0.062, y: -0.006, z: -0.028, len1: 0.046, len2: 0.040, r: 0.015, isThumb: true},
    {name: 'index', x: -sideSign * 0.040, y: 0.006, z: -0.076, len1: 0.056, len2: 0.044, r: 0.013},
    {name: 'middle', x: -sideSign * 0.012, y: 0.008, z: -0.080, len1: 0.062, len2: 0.048, r: 0.0135},
    {name: 'ring', x: sideSign * 0.016, y: 0.006, z: -0.076, len1: 0.056, len2: 0.044, r: 0.013},
    {name: 'pinky', x: sideSign * 0.042, y: 0.002, z: -0.068, len1: 0.046, len2: 0.036, r: 0.0115},
  ]

  for (let i = 0; i < fingerSpecs.length; i++) {
    const f = fingerSpecs[i]
    const mcp = new THREE.Group()
    mcp.position.set(f.x, f.y, f.z)
    wrist.add(mcp)

    const seg1 = new THREE.Mesh(trackGeo(new THREE.CylinderGeometry(f.r * 0.88, f.r, f.len1, 7)), mats.hand)
    seg1.rotation.x = Math.PI / 2
    seg1.position.z = -f.len1 * 0.5
    mcp.add(seg1)

    const pip = new THREE.Group()
    pip.position.z = -f.len1
    mcp.add(pip)

    const seg2 = new THREE.Mesh(trackGeo(new THREE.CylinderGeometry(f.r * 0.72, f.r * 0.86, f.len2, 7)), mats.hand)
    seg2.rotation.x = Math.PI / 2
    seg2.position.z = -f.len2 * 0.5
    pip.add(seg2)

    fingers.push({mcp, pip, index: i, isThumb: Boolean(f.isThumb)})
  }

  return {root, wrist, forearm, sigilRing, fingers, sideSign}
}

/**
 * Skyrim-Style Dual First-Person Viewmodel + Doctor Strange Time-Stone Rings.
 * Dedicated scene & fixed 60-deg FOV camera so hands & rings NEVER clip through world walls or citizens.
 */
export function createFirstPersonViewmodel({THREE, fov = 60, aspect = 16 / 9} = {}) {
  const scene = new THREE.Scene()
  scene.name = 'fp-viewmodel-overlay'
  // Match main camera near/far (0.08..700) so depth-buffer values match 1:1 in linearDepthAt() for ultra-detailed FP hand LOD!
  const camera = new THREE.PerspectiveCamera(fov, aspect, 0.08, 700)
  camera.position.set(0, 0, 0)

  // Dedicated studio key + subtle cyan/warm rim lights for natural multi-tone sculpted ASCII hands
  const key = new THREE.DirectionalLight('#ffeed8', 1.45)
  key.position.set(1.2, 2.2, 2.5)
  const rim = new THREE.DirectionalLight('#4ef2ff', 0.95)
  rim.position.set(-2.0, 1.0, -1.5)
  const amb = new THREE.HemisphereLight('#b4dcff', '#3a2448', 0.78)
  scene.add(key, rim, amb)

  const ownedGeos = []
  const ownedMats = []
  const trackGeo = g => { ownedGeos.push(g); return g }
  const trackMat = m => { ownedMats.push(m); return m }

  // Normal multi-tone shaded materials for first-person hands (warm skin/gloves, brushed bronze/steel bracer, dark charcoal sleeve)
  const handMat = createMyr5Material(THREE, {primary: '#d8a98a', finish: 'satin', roughness: 0.62, metalness: 0.05, keyStrength: 0.52, clarity: false, asciiMaterial: 'character'})
  const metalMat = createMyr5Material(THREE, {primary: '#b49562', finish: 'brushed-metal', roughness: 0.28, metalness: 0.78, keyStrength: 0.60, clarity: false, asciiMaterial: 'metal'})
  const sleeveMat = createMyr5Material(THREE, {primary: '#2c3246', finish: 'matte', roughness: 0.86, metalness: 0.06, keyStrength: 0.48, clarity: false, asciiMaterial: 'character'})

  const makeSlot = side => {
    const sideSign = side === 'left' ? -1 : 1
    const sigilMat = lineMaterial(THREE, '#68ff9e')
    trackMat(sigilMat)

    const rig = buildArticulatedHand(THREE, sideSign, {hand: handMat, metal: metalMat, sleeve: sleeveMat, sigil: sigilMat}, trackGeo)
    const rings = createTimeStoneRingRig(THREE, trackGeo, trackMat)
    rig.wrist.add(rings.root)
    protectHand(rig.root)
    scene.add(rig.root)

    // Floating bottom-left / bottom-right anchors lifted cleanly above the bottom edge so detached wrists are clearly floating
    const anchor = {x: sideSign * 0.34, y: -0.20, z: -0.66}
    return {
      side,
      sideSign,
      rig,
      rings,
      sigilMat,
      anchor,
      signId: 'idle_open',
      confirmPop: 0, // 0..1 decays over 120ms
      castPop: 0,
      punchT: -1,
      punchKind: 'cross', punchPower: 1, punchFrom: undefined, onContact: null, at: null,
      hold: null,       // (slot, dt) while holdables.js moves this arm
      phaseOffset: side === 'left' ? 0.0 : 1.85, // offset phases so L & R feel organic, never mirrored!
    }
  }

  const slots = {left: makeSlot('left'), right: makeSlot('right')}
  const motion = createHandMotionMapper(THREE)
  const procPos = new THREE.Vector3(), procQuat = new THREE.Quaternion(), procEuler = new THREE.Euler()
  const lag = {yaw: 0, pitch: 0, roll: 0}
  let time = 0
  let walkCycle = 0
  let guardBlend = 0
  let flyBlend = 0, readyBlend = 0, readyT = 0, held = 0, tilt = 0
  let visible = true

  /** Applies a static freeze-frame pose snapshot to a hand (zero baked AnimationClips -> zero extra VRAM). */
  function applyFreezePose(slot, signId) {
    const spec = SIGN_CATALOG[signId] ?? SIGN_CATALOG.idle_open
    const pf = spec.pose_freeze_frame
    const s = slot.sideSign
    // Pose the 5 articulated fingers to the exact freeze-frame curl mask
    for (const f of slot.rig.fingers) {
      const curl = pf.finger_curl_mask[f.index] ?? 0.2
      if (f.isThumb) {
        f.mcp.rotation.set(-0.25 - curl * 0.72, s * (0.38 - curl * 0.62), s * (0.35 + curl * 0.35))
        f.pip.rotation.set(-curl * 0.95, 0, 0)
      } else {
        const spreadIdx = f.index - 2.2
        f.mcp.rotation.set(-curl * 1.42, -spreadIdx * pf.finger_spread * 0.22 * s, 0)
        f.pip.rotation.set(-curl * 1.38, 0, 0)
      }
    }
    // Base wrist orientation from freeze frame (mirrored cleanly for left/right)
    slot.rig.wrist.rotation.set(
      pf.wrist_euler[0],
      pf.wrist_euler[1] * s,
      pf.wrist_euler[2] * s
    )
    slot.sigilMat.color.set(spec.color || '#68ff9e')
  }

  // Initialize both hands to relaxed Skyrim idle_open freeze frame
  applyFreezePose(slots.left, 'idle_open')
  applyFreezePose(slots.right, 'idle_open')

  return {
    scene,
    camera,
    slots,
    motion,
    floating: true,
    get visible() { return visible },
    set visible(v) { visible = Boolean(v) },
    /** Off while the camera looks at him from outside. The overlay itself stays, for the picture's depth is made with it. */
    set hands(on) { slots.left.rig.root.visible = slots.right.rig.root.visible = on }, get hands() { return slots.left.rig.root.visible },

    /** Feeds MediaPipe 21-landmark hand data directly into the floating hands' motion-control mapper. */
    setMotionLandmarks(handLandmarks, now) { return motion.setLandmarks(handLandmarks, now) },
    /** Feeds external 6-DoF XR / mocap controller poses directly into a floating hand. */
    setExternalHandPose(side, pose, now) { return motion.setExternalPose(side, pose, now) },
    clearMotion(side = null) { motion.clear(side) },

    /** Returns live local floating transforms & finger states for both hands so 3rd-person floating hands mirror 1st-person 1:1. */
    getFloatingState() {
      const snap = side => {
        const s = slots[side], ch = motion.hands[side]
        const spec = SIGN_CATALOG[s.signId] ?? SIGN_CATALOG.idle_open
        return {
          side,
          position: {x: s.rig.root.position.x, y: s.rig.root.position.y, z: s.rig.root.position.z},
          quaternion: {x: s.rig.root.quaternion.x, y: s.rig.root.quaternion.y, z: s.rig.root.quaternion.z, w: s.rig.root.quaternion.w},
          wristRotation: {x: s.rig.wrist.rotation.x, y: s.rig.wrist.rotation.y, z: s.rig.wrist.rotation.z},
          signId: s.signId,
          fingerCurls: ch.weight > 0.05 ? [...ch.fingerCurls] : [...(spec.pose_freeze_frame?.finger_curl_mask ?? [0.2, 0.2, 0.2, 0.2, 0.2])],
          ringCount: s.rings.sequence.length,
          ringColor: '#' + s.sigilMat.color.getHexString(),
          motionActive: ch.active && ch.weight > 0.05,
          motionWeight: ch.weight,
          punching: s.punchT >= 0,
        }
      }
      return {floating: true, left: snap('left'), right: snap('right')}
    },

    /** Real hands (player-hands.js) over the built ones, as soon as their pack is read — always floating, never attached to forearms. */
    wear(gltf) {
      const plate = createMyr5Material(THREE, {primary: '#d8a98a', finish: 'satin', roughness: .62, metalness: .05, keyStrength: .55, clarity: false, asciiMaterial: 'character'})
      const joint = createMyr5Material(THREE, {primary: '#cf9a80', finish: 'satin', roughness: .62, metalness: .05, keyStrength: .55, clarity: false, asciiMaterial: 'character'})
      trackMat(plate); trackMat(joint)
      wearHands({THREE, gltf, slots, mats: {plate, joint, metal: metalMat}})
      for (const slot of Object.values(slots)) protectHand(slot.rig.root)
      for (const s of [slots.left, slots.right]) {
        if (s.rig.forearm) s.rig.forearm.visible = false
        s.anchor.x = s.sideSign * 0.35
        s.anchor.y = -.185
        s.anchor.z = -.68
        s.rig.root.scale.setScalar(1.06)
      }
    },

    resize(newAspect) {
      if (Number.isFinite(newAspect) && newAspect > 0.2) {
        camera.aspect = newAspect
        camera.updateProjectionMatrix()
      }
    },

    /** Locks a hand into a freeze-frame pose with 120 ms confirmation pop & optional Time-Stone ring sequence append! */
    setHandSign(side, signId, {appendRing = false, confirmPop = true} = {}) {
      const slot = slots[side]
      if (!slot || !SIGN_CATALOG[signId]) return
      slot.signId = signId
      applyFreezePose(slot, signId)
      if (confirmPop && signId !== 'idle_open') slot.confirmPop = 1.0
      if (appendRing && signId !== 'idle_open' && signId !== 'fist_guard') {
        slot.rings.pushFactor(signId)
      }
    },

    /** Appends a spell-variable factor directly onto a hand's growing Doctor Strange Time-Stone ring sequence. */
    addRingFactor(side, signId) {
      const slot = slots[side]
      if (!slot) return 0
      slot.signId = signId
      applyFreezePose(slot, signId)
      slot.confirmPop = 1.0
      return slot.rings.pushFactor(signId)
    },

    clearRings(side = null) {
      if (side && slots[side]) slots[side].rings.clear()
      else { slots.left.rings.clear(); slots.right.rings.clear() }
    },

    getSequence(side = 'right') {
      return (slots[side]?.rings.sequence ?? []).map(s => ({...s}))
    },

    /** Drives GTA 1-2-3 melee punch directly on the Skyrim left/right hands. */
    /** onContact: called when the fist is all the way out. held(): the arms stand still while the blow bites. */
    hold(secs) { held = Math.max(held, secs) },
    triggerPunch(combo = 1, power = 1, onContact = null) {
      let side = combo === 2 ? 'left' : 'right'; if (slots[side].hold) side = side === 'left' ? 'right' : 'left'      // a hand that has something strikes nobody (holdables.js)
      if (slots[side].hold) return onContact?.()
      const slot = slots[side]
      slot.onContact?.()                                                   // the last one landed, even if the next came sooner
      slot.punchFrom = slot.at ?? undefined
      slot.punchT = 0; readyT = 3
      slot.punchPower = power; slot.onContact = onContact
      slot.punchKind = combo >= 3 ? 'upper' : combo === 2 ? 'hook' : 'cross'
      applyFreezePose(slot, 'fist_guard')
    },

    /** Drives arcane cast release thrust & Time-Stone ring burst on the casting hand(s). */
    triggerCastRelease(side = 'right', {clearAfter = true} = {}) {
      const targets = side === 'both' ? [slots.left, slots.right] : [slots[side]].filter(Boolean)
      for (const s of targets) {
        if (s.hold) continue
        s.castPop = 1.0
        s.rings.triggerCastFlare()
        if (clearAfter) s.rings.clear()
      }
    },

    /** Updates zero-VRAM procedural floating sway, walk bob, damped head-lean/turn lag, punches, guard, Time-Stone rings & live motion-control mapping. */
    update(dt, {walkSpeed = 0, yawDelta = 0, pitchDelta = 0, headLean = null, guarding = false, flying = null, strafe = 0, motionNow = undefined} = {}) {
      if (!visible) { for (const s of [slots.left, slots.right]) { s.punchT = -1; s.at = null; const land = s.onContact; s.onContact = null; land?.() } return }
      motion.update(dt, motionNow)
      held = Math.max(0, held - dt); readyT = Math.max(0, readyT - dt)
      readyBlend += ((flying !== null || readyT > 0 ? 1 : 0) - readyBlend) * Math.min(1, dt * (flying !== null || readyT > 0 ? 14 : 4))
      tilt += (strafe - tilt) * Math.min(1, dt * 7)                       // the hands lean against the way he goes
      time += dt
      walkCycle += dt * (2.5 + walkSpeed * 2.2)
      guardBlend += ((guarding ? 1 : 0) - guardBlend) * Math.min(1, dt * 12)
      flyBlend += ((flying ?? 0) - flyBlend) * Math.min(1, dt * 10)          // -1 fists drawn back, 1 fists ahead

      // Damped spring lag against camera rotation & THREE.Euler('YXZ') head-lean
      const leanRoll = headLean ? -(headLean.roll || 0) * (Math.PI / 180) * 0.45 : 0
      const targetLagYaw = Math.max(-0.08, Math.min(0.08, -yawDelta * 1.4))
      const targetLagPitch = Math.max(-0.06, Math.min(0.06, -pitchDelta * 1.4))
      const spring = 1 - Math.exp(-dt * 11)
      lag.yaw += (targetLagYaw - lag.yaw) * spring
      lag.pitch += (targetLagPitch - lag.pitch) * spring
      lag.roll += (leanRoll - lag.roll) * spring

      const walkAmp = Math.min(1, walkSpeed / 3.5)

      for (const slot of [slots.left, slots.right]) {
        const spec = SIGN_CATALOG[slot.signId] ?? SIGN_CATALOG.idle_open
        const pf = spec.pose_freeze_frame
        const s = slot.sideSign
        const hz = pf.idle_swing_hz ?? 1.0
        const [ampX, ampY] = pf.idle_swing_amp ?? [0.015, 0.022]

        // Dual-frequency organic idle sway with offset phase between Left & Right
        const p = time * hz * Math.PI * 2 + slot.phaseOffset
        const swayX = Math.sin(p * 0.5) * ampX + Math.cos(walkCycle) * 0.018 * walkAmp * s
        const swayY = Math.sin(p) * ampY + Math.abs(Math.sin(walkCycle)) * 0.024 * walkAmp
        const swayZ = Math.cos(p * 0.5) * (ampX * 0.6)

        // 120 ms confirmation pop spring impulse (upward + forward snap)
        slot.confirmPop = Math.max(0, slot.confirmPop - dt / 0.12)
        const popCurve = Math.sin(slot.confirmPop * Math.PI)
        const popZ = (pf.confirm_impulse_z ?? -0.06) * popCurve
        const popY = 0.028 * popCurve

        // Cast release forward thrust
        slot.castPop = Math.max(0, slot.castPop - dt * 4.2)
        const castThrust = Math.sin(slot.castPop * Math.PI)

        // A blow of this hand, or the pull of the other one's (arm-moves.js)
        let m = null
        if (slot.punchT >= 0) {
          slot.punchT += held > 0 ? 0 : dt
          m = blowPose(slot.punchKind, slot.punchT, slot.punchPower, slot.punchFrom)
          if (slot.punchT >= CONTACT && slot.onContact) { const land = slot.onContact; slot.onContact = null; land() }
          if (!m) { slot.punchT = -1; applyFreezePose(slot, slot.signId) }
        }
        slot.at = m
        const other = slot.side === 'left' ? slots.right : slots.left, pull = m || other.punchT < 0 ? 0 : counter(other.punchT)
        const punchX = m ? s * m.x : s * .035 * pull, punchY = m ? m.y : .02 * pull, punchZ = m ? m.z : .05 * pull
        const punchRx = m?.rx ?? 0, punchRy = m ? s * m.ry : 0, punchRz = m ? s * m.rz : 0

        // Guard defensive pose blend (both hands raise inward)
        const ahead = Math.max(0, flyBlend), back = Math.max(0, -flyBlend)
        const up = guardOf(s), ready = readyBlend * (1 - guardBlend) * (1 - ahead)
        const gX = -s * (0.15 * guardBlend + 0.16 * ahead - 0.05 * back) + s * up.x * ready
        const gY = 0.12 * guardBlend + 0.15 * ahead - 0.05 * back + up.y * ready
        const gZ = -0.06 * guardBlend - 0.2 * ahead + 0.12 * back + up.z * ready
        if ((guardBlend > 0.45 || readyBlend > 0.45) && slot.punchT < 0) applyFreezePose(slot, 'fist_guard')      // in the air his hands stay fists
        else if (guardBlend + readyBlend > 0.05 && slot.punchT < 0) applyFreezePose(slot, slot.signId)

        // Raise hand slightly into view when Time-Stone rings are actively weaving
        const ringLift = slot.rings.sequence.length > 0 ? 0.055 : 0
        const ringInward = slot.rings.sequence.length > 0 ? -s * 0.045 : 0

        // Gentle zero-gravity hover bob emphasizing disconnected floating hands
        const floatBob = Math.sin(time * 2.1 + slot.phaseOffset) * 0.011
        procPos.set(
          slot.anchor.x + swayX + lag.yaw + punchX + gX + ringInward,
          slot.anchor.y + swayY + floatBob + lag.pitch + popY + punchY + gY + ringLift,
          slot.anchor.z + swayZ + popZ - castThrust * 0.18 + punchZ + gZ
        )
        procEuler.set(
          0.16 + lag.pitch * 1.6 + punchRx + castThrust * 0.22,
          -s * 0.22 + lag.yaw * 1.4 + punchRy,
          s * 0.10 + lag.roll + punchRz - s * 0.35 * guardBlend + s * up.rz * ready - tilt * .16
        )
        procQuat.setFromEuler(procEuler)

        // Blend seamlessly into live user motion-control pose when tracked (unless punching/holding)
        const ch = motion.hands[slot.side]
        const trackW = (slot.punchT < 0 && !slot.hold && ch.weight > 0.004) ? ch.weight : 0
        if (trackW > 0) {
          slot.rig.root.position.copy(procPos).lerp(ch.position, trackW)
          slot.rig.root.quaternion.copy(procQuat).slerp(ch.quaternion, trackW)
          // Articulate built fallback fingers directly from user finger joints when tracked
          for (const f of slot.rig.fingers) {
            const j = ch.fingerJoints[f.index]
            const c1 = j?.[0] ?? ch.fingerCurls[f.index] ?? 0.2
            const c2 = j?.[1] ?? ch.fingerCurls[f.index] ?? 0.2
            const sp = ch.fingerSpreads[f.index] ?? 0
            if (f.isThumb) {
              f.mcp.rotation.set(-0.22 - c1 * 0.72, s * (0.36 - c1 * 0.58), s * (0.32 + c1 * 0.34))
              f.pip.rotation.set(-c2 * 0.95, 0, 0)
            } else {
              f.mcp.rotation.set(-c1 * 1.42, sp * 0.24 * s, 0)
              f.pip.rotation.set(-c2 * 1.38, 0, 0)
            }
          }
          slot.rig.wrist.rotation.set(0, 0, 0)
        } else {
          slot.rig.root.position.copy(procPos)
          slot.rig.root.quaternion.copy(procQuat)
        }

        if (!slot.hold?.(slot, dt)) {
          if (trackW > 0.05 && slot.fingers?.applyMotion) {
            slot.fingers.applyMotion(dt, ch, trackW)
          } else {
            slot.fingers?.update(dt, (slot.punchT >= 0 || guardBlend > .45 || readyBlend > .45 ? SIGN_CATALOG.fist_guard : spec).pose_freeze_frame,
              slot.signId === 'idle_open' && slot.punchT < 0 && guardBlend < .45 && readyBlend < .45, lag)
          }
        }

        // Wrist sigil glow flare on confirmation pop or active motion tracking
        slot.rig.sigilRing.scale.setScalar(1 + popCurve * 0.35 + castThrust * 0.25 + trackW * 0.14)

        // Update Doctor Strange Time-Stone concentric spell rings!
        slot.rings.update(dt, time, slot.full)
      }
    },

    dispose() {
      slots.left.rings.dispose()
      slots.right.rings.dispose()
      for (const g of ownedGeos) g.dispose()
      for (const m of ownedMats) m.dispose()
    },
  }
}
