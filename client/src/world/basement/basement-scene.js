// Dedicated non-AR 16m x 3.4m x 14m Horror Haunt Basement scene.
// Uses bundled Three.js r187, Sandbox GLB loader (`loadBody` + `bindActor` + `poseMonster`),
// HauntMonster shader port, Bodycam + 14 WORLD_* / 18 preset shader pass, and pooled StyleDebris.

import {THREE, label} from '../stage.js'
import {GLTFLoader} from 'spatial-loader'
import {loadBody} from '../sandbox/still-body.js'
import {bindActor, poseMonster} from '../sandbox/actor-rig.js'
import {bytesOf} from '../gods.js'
import {BASEMENT_NODES, nodePosition} from './roguelite-director.js'
import {createHauntMonsterMaterial, resolveHauntAssetId, disposeSkinTextureCache} from './haunt-monster-material.js'
import {createHauntBodycamPass} from './haunt-bodycam-pass.js'
import {BASEMENT_BOUNDS, DEBRIS_STYLES, VISUAL_FEATURES_DEFAULT} from './haunt-data.js'
import {createBasementGreebles} from './basement-greebles.js'
import {createBasementSurfaces} from './basement-surfaces.js'
import {createBasementDebrisFx} from './basement-debris-fx.js'
import {createBasementAtmosphere} from './basement-atmosphere.js'
import {createCinematicHorrorCamera} from './basement-camera.js'
import {createMazeRoundController} from './basement-maze-gen.js'
import {createBasementMaze3D} from './basement-maze-3d.js'
export {BASEMENT_BOUNDS, DEBRIS_STYLES, VISUAL_FEATURES_DEFAULT}

function makeProceduralTile(drawFn, size = 256) {
  const c = document.createElement('canvas')
  c.width = c.height = size
  const ctx = c.getContext('2d')
  if (ctx) drawFn(ctx, size)
  const tex = new THREE.CanvasTexture(c)
  tex.colorSpace = THREE.SRGBColorSpace
  tex.wrapS = tex.wrapT = THREE.RepeatWrapping
  return tex
}

export function createBasementScene({renderer, imports, lean = false} = {}) {
  const scene = new THREE.Scene()
  scene.background = new THREE.Color('#0c0f14')
  scene.fog = new THREE.FogExp2('#0c0f14', 0.08)

  const bodycam = renderer ? createHauntBodycamPass({renderer, presetsJson: imports?.stylePresets || null}) : null
  const loader = typeof document !== 'undefined' && GLTFLoader ? new GLTFLoader() : null
  const disposables = []
  const track = x => { if (x) disposables.push(x); return x }

  // Player kinematic pose inside basement (decoupled from AR spatial anchors)
  const player = {
    x: -4.8,
    y: 0,
    z: -3.2,
    yaw: -Math.PI * 0.72,
    pitch: -0.04,
    sidestepT: 0,
    sidestepDir: 0,
  }
  const forward = new THREE.Vector3()
  const right = new THREE.Vector3()
  const eyePos = new THREE.Vector3()
  const camQuat = new THREE.Quaternion()

  // Procedural masonry, concrete & timber textures (zero network)
  const floorTex = track(makeProceduralTile((g, s) => {
    g.fillStyle = '#464c56'
    g.fillRect(0, 0, s, s)
    g.strokeStyle = '#30353e'
    g.lineWidth = 3
    for (let i = 0; i <= 4; i++) {
      const p = (i * s) / 4
      g.beginPath(); g.moveTo(p, 0); g.lineTo(p, s); g.stroke()
      g.beginPath(); g.moveTo(0, p); g.lineTo(s, p); g.stroke()
    }
    for (let i = 0; i < 650; i++) {
      g.fillStyle = i % 2 ? 'rgba(255,255,255,0.05)' : 'rgba(0,0,0,0.06)'
      g.fillRect((i * 73) % s, (i * 139) % s, 3, 3)
    }
  }))
  floorTex.repeat.set(8, 7)

  const wallTex = track(makeProceduralTile((g, s) => {
    g.fillStyle = '#504d48'
    g.fillRect(0, 0, s, s)
    for (let row = 0; row < 8; row++) {
      const y = (row * s) / 8
      const off = row % 2 ? s / 8 : 0
      for (let col = -1; col < 5; col++) {
        const x = (col * s) / 4 + off
        g.fillStyle = (row + col) % 2 ? '#5c5953' : '#4a4742'
        g.fillRect(x + 2, y + 2, s / 4 - 4, s / 8 - 4)
      }
    }
  }))
  wallTex.repeat.set(6, 2)

  const floorMat = track(new THREE.MeshStandardMaterial({map: floorTex, roughness: 0.92, metalness: 0.05}))
  const wallMat = track(new THREE.MeshStandardMaterial({map: wallTex, roughness: 0.94, metalness: 0.04}))
  const woodMat = track(new THREE.MeshStandardMaterial({color: '#4e3928', roughness: 0.88}))
  const steelMat = track(new THREE.MeshStandardMaterial({color: '#48505a', roughness: 0.45, metalness: 0.65}))
  const ceilMat = track(new THREE.MeshStandardMaterial({color: '#201e1c', roughness: 0.96}))
  const boxGeo = track(new THREE.BoxGeometry(1, 1, 1))

  const placeBox = (w, h, d, x, y, z, mat) => {
    const m = new THREE.Mesh(boxGeo, mat)
    m.scale.set(w, h, d)
    m.position.set(x, y, z)
    m.receiveShadow = true
    m.castShadow = !lean && y > 0.2
    scene.add(m)
    return m
  }

  // Legacy room shell: 16m x 3.4m x 14m (hidden when Step 2 displaced room shell is enabled)
  const legacyShellGroup = new THREE.Group()
  legacyShellGroup.name = 'legacy-room-shell'
  const placeShellBox = (w, h, d, x, y, z, mat) => {
    const m = new THREE.Mesh(boxGeo, mat)
    m.scale.set(w, h, d)
    m.position.set(x, y, z)
    m.receiveShadow = true
    m.castShadow = !lean && y > 0.2
    legacyShellGroup.add(m)
    return m
  }
  const legacyFloor = placeShellBox(16.4, 0.2, 14.4, 0, -0.1, 0, floorMat)
  placeShellBox(16.4, 0.2, 14.4, 0, 3.5, 0, ceilMat)
  placeShellBox(16.4, 3.6, 0.3, 0, 1.7, -7.15, wallMat) // North
  placeShellBox(16.4, 3.6, 0.3, 0, 1.7, 7.15, wallMat)  // South
  placeShellBox(0.3, 3.6, 14.4, -8.15, 1.7, 0, wallMat) // West
  placeShellBox(0.3, 3.6, 14.4, 8.15, 1.7, 0, wallMat)  // East
  // Timber ceiling joists
  for (let z = -5.5; z <= 5.5; z += 2.2) {
    placeShellBox(16.0, 0.22, 0.24, 0, 3.28, z, woodMat)
  }
  scene.add(legacyShellGroup)

  // Classic basement props (non-blocking perimeter clutter — hidden when Step 1 greebling is enabled)
  const legacyPropsGroup = new THREE.Group()
  legacyPropsGroup.name = 'legacy-basement-props'
  const placeLegacyBox = (w, h, d, x, y, z, mat) => {
    const m = new THREE.Mesh(boxGeo, mat)
    m.scale.set(w, h, d)
    m.position.set(x, y, z)
    m.receiveShadow = true
    m.castShadow = !lean && y > 0.2
    legacyPropsGroup.add(m)
    return m
  }
  placeLegacyBox(1.4, 2.0, 1.4, 6.4, 1.0, -5.6, steelMat) // Furnace
  placeLegacyBox(0.35, 1.5, 0.35, 6.4, 2.75, -5.6, steelMat) // Flue pipe
  placeLegacyBox(2.4, 0.9, 0.9, 6.2, 0.45, 2.4, woodMat) // Workbench
  placeLegacyBox(0.6, 2.1, 2.8, -7.4, 1.05, 2.7, woodMat) // Storage rack (clear of W door)
  placeLegacyBox(2.6, 2.1, 0.6, -2.6, 1.05, 6.5, woodMat) // South shelf (clear of S door)
  scene.add(legacyPropsGroup)

  // Illuminated exit stairwell / bulkhead back to starter player home
  const exitGroup = new THREE.Group()
  exitGroup.position.set(BASEMENT_BOUNDS.exitPos.x, 0, BASEMENT_BOUNDS.exitPos.z)
  exitGroup.userData.basementExit = true
  for (let i = 0; i < 6; i++) {
    const step = new THREE.Mesh(boxGeo, woodMat)
    step.scale.set(1.9, 0.24, 0.42)
    step.position.set(0, 0.14 + i * 0.28, -i * 0.32)
    step.userData.basementExit = true
    exitGroup.add(step)
  }
  const doorMat = track(new THREE.MeshStandardMaterial({color: '#6b4c30', emissive: '#281808', emissiveIntensity: 0.45, roughness: 0.7}))
  const door = new THREE.Mesh(boxGeo, doorMat)
  door.scale.set(1.9, 2.2, 0.18)
  door.position.set(0, 1.8, -1.7)
  door.userData.basementExit = true
  exitGroup.add(door)

  const exitSignTex = track(label('EXIT TO HOME [E]', {w: 512, h: 112, size: 42, colour: '#eafff3', back: '#15442b', middle: true}))
  const exitSign = new THREE.Mesh(
    track(new THREE.PlaneGeometry(1.75, 0.38)),
    track(new THREE.MeshBasicMaterial({map: exitSignTex}))
  )
  exitSign.position.set(0, 2.9, -1.45)
  exitSign.userData.basementExit = true
  exitGroup.add(exitSign)

  const exitLamp = new THREE.PointLight('#a6ffd2', 2.8, 7.5, 1.4)
  exitLamp.position.set(0, 2.55, -0.7)
  exitGroup.add(exitLamp)
  scene.add(exitGroup)

  // Hanging bare bulb + ambient fill (legacy mesh hidden when Step 1 greebling supplies caged pendant lamp)
  const legacyBulbGroup = new THREE.Group()
  legacyBulbGroup.name = 'legacy-bulb'
  const bulbMesh = new THREE.Mesh(
    track(new THREE.SphereGeometry(0.11, 12, 10)),
    track(new THREE.MeshBasicMaterial({color: '#ffe4a8'}))
  )
  bulbMesh.position.set(0, 2.9, 0)
  legacyBulbGroup.add(bulbMesh)
  const cordMesh = new THREE.Mesh(
    track(new THREE.CylinderGeometry(0.015, 0.015, 0.55, 6)),
    steelMat
  )
  cordMesh.position.set(0, 3.18, 0)
  legacyBulbGroup.add(cordMesh)
  scene.add(legacyBulbGroup)

  const bulbLight = new THREE.PointLight('#ffe2ad', 8.5, 24, 1.0)
  bulbLight.position.set(0, 2.82, 0)
  scene.add(bulbLight)
  const fillLightA = new THREE.PointLight('#9bb4d2', 2.4, 18, 1.0)
  fillLightA.position.set(-4.5, 2.7, -3.0)
  const fillLightB = new THREE.PointLight('#9bb4d2', 2.4, 18, 1.0)
  fillLightB.position.set(4.5, 2.7, 3.2)
  scene.add(fillLightA, fillLightB)
  const hemiLight = new THREE.HemisphereLight('#bed1e6', '#464038', 2.2)
  scene.add(hemiLight)

  // Camera flashlight (SpotLight)
  const flashlight = new THREE.SpotLight('#fff6df', 9.0, 22, Math.PI * 0.34, 0.55, 0.9)
  const flashTarget = new THREE.Object3D()
  scene.add(flashlight, flashTarget)
  flashlight.target = flashTarget

  // Pooled 3D attackers with 6 distinct silhouettes by enemy kind (non-boss enemies)
  const MAX_ATTACKERS = 12
  const attackerBodyMat = track(new THREE.MeshStandardMaterial({color: '#6d3030', emissive: '#280a0a', roughness: 0.78}))
  const attackerMetalMat = track(new THREE.MeshStandardMaterial({color: '#4e5968', emissive: '#111827', metalness: 0.65, roughness: 0.38}))
  const attackerEyeMat = track(new THREE.MeshBasicMaterial({color: '#ffdf6b'}))
  const attackerRedEyeMat = track(new THREE.MeshBasicMaterial({color: '#ff5252'}))
  const attackerWispMat = track(new THREE.MeshStandardMaterial({color: '#67e8f9', emissive: '#0ea5e9', emissiveIntensity: 1.2, roughness: 0.25, transparent: true, opacity: 0.85}))
  const attackerGeos = {
    humanBody: track(new THREE.CapsuleGeometry(0.24, 0.62, 6, 10)),
    humanHead: track(new THREE.SphereGeometry(0.18, 10, 8)),
    eyeBar: track(new THREE.BoxGeometry(0.24, 0.06, 0.08)),
    quadTorso: track(new THREE.BoxGeometry(0.42, 0.32, 0.88)),
    quadHead: track(new THREE.BoxGeometry(0.28, 0.26, 0.34)),
    quadLeg: track(new THREE.BoxGeometry(0.1, 0.44, 0.1)),
    quadEar: track(new THREE.ConeGeometry(0.06, 0.18, 4)),
    wingCore: track(new THREE.SphereGeometry(0.16, 8, 8)),
    wingBlade: track(new THREE.BoxGeometry(0.68, 0.04, 0.28)),
    wispCore: track(new THREE.OctahedronGeometry(0.26, 0)),
    wispHalo: track(new THREE.TorusGeometry(0.4, 0.035, 6, 18)),
    spiderBody: track(new THREE.SphereGeometry(0.24, 10, 8)),
    spiderAbd: track(new THREE.SphereGeometry(0.32, 10, 8)),
    spiderLeg: track(new THREE.BoxGeometry(0.62, 0.05, 0.05)),
    droneHull: track(new THREE.OctahedronGeometry(0.34, 0)),
    droneRing: track(new THREE.BoxGeometry(0.84, 0.08, 0.22)),
  }
  function classifyAttackerKind(kindRaw) {
    const k = String(kindRaw || '').toLowerCase()
    if (/hound|wolf|pup|dog|beast|stalker|hellhound/.test(k)) return 'quadruped'
    if (/bat|crow|bird|moth|harpy|wasp|swarm/.test(k)) return 'winged'
    if (/wisp|shade|shadow|ghost|spirit|smoke|wraith/.test(k)) return 'wisp'
    if (/spider|brood|crawler|scarab|roach|rat/.test(k)) return 'spider'
    if (/drone|spark|turret|automaton|sentinel|bot/.test(k)) return 'drone'
    return 'humanoid'
  }
  function buildAttackerVariant(variant) {
    const g = new THREE.Group()
    g.visible = false
    const mk = (geo, mat, x, y, z, rx = 0, ry = 0, rz = 0) => {
      const m = new THREE.Mesh(geo, mat)
      m.position.set(x, y, z)
      if (rx || ry || rz) m.rotation.set(rx, ry, rz)
      m.castShadow = !lean
      g.add(m)
      return m
    }
    if (variant === 'quadruped') {
      mk(attackerGeos.quadTorso, attackerBodyMat, 0, 0.56, 0)
      mk(attackerGeos.quadHead, attackerBodyMat, 0, 0.72, 0.5)
      mk(attackerGeos.quadEar, attackerBodyMat, -0.09, 0.91, 0.44)
      mk(attackerGeos.quadEar, attackerBodyMat, 0.09, 0.91, 0.44)
      mk(attackerGeos.eyeBar, attackerEyeMat, 0, 0.75, 0.67)
      mk(attackerGeos.quadLeg, attackerBodyMat, -0.16, 0.22, 0.28)
      mk(attackerGeos.quadLeg, attackerBodyMat, 0.16, 0.22, 0.28)
      mk(attackerGeos.quadLeg, attackerBodyMat, -0.16, 0.22, -0.28)
      mk(attackerGeos.quadLeg, attackerBodyMat, 0.16, 0.22, -0.28)
    } else if (variant === 'winged') {
      mk(attackerGeos.wingCore, attackerBodyMat, 0, 1.48, 0)
      mk(attackerGeos.wingBlade, attackerBodyMat, -0.44, 1.54, -0.04, 0, 0.22, 0.25)
      mk(attackerGeos.wingBlade, attackerBodyMat, 0.44, 1.54, -0.04, 0, -0.22, -0.25)
      mk(attackerGeos.eyeBar, attackerRedEyeMat, 0, 1.5, 0.15)
    } else if (variant === 'wisp') {
      mk(attackerGeos.wispCore, attackerWispMat, 0, 1.32, 0)
      mk(attackerGeos.wispHalo, attackerWispMat, 0, 1.32, 0, Math.PI * 0.35, 0, 0)
    } else if (variant === 'spider') {
      mk(attackerGeos.spiderBody, attackerBodyMat, 0, 0.3, 0.12)
      mk(attackerGeos.spiderAbd, attackerBodyMat, 0, 0.38, -0.3)
      mk(attackerGeos.eyeBar, attackerRedEyeMat, 0, 0.34, 0.36)
      for (const lz of [-0.18, 0.0, 0.18, 0.32]) {
        mk(attackerGeos.spiderLeg, attackerBodyMat, -0.32, 0.22, lz, 0, lz * 0.9, -0.42)
        mk(attackerGeos.spiderLeg, attackerBodyMat, 0.32, 0.22, lz, 0, -lz * 0.9, 0.42)
      }
    } else if (variant === 'drone') {
      mk(attackerGeos.droneHull, attackerMetalMat, 0, 1.34, 0)
      mk(attackerGeos.droneRing, attackerMetalMat, 0, 1.34, 0)
      mk(attackerGeos.eyeBar, attackerRedEyeMat, 0, 1.36, 0.32)
    } else {
      mk(attackerGeos.humanBody, attackerBodyMat, 0, 0.56, 0)
      mk(attackerGeos.humanHead, attackerBodyMat, 0, 1.14, 0.04)
      mk(attackerGeos.eyeBar, attackerEyeMat, 0, 1.16, 0.2)
    }
    return g
  }
  const VARIANT_KEYS = ['humanoid', 'quadruped', 'winged', 'wisp', 'spider', 'drone']
  const attackerPool = Array.from({length: MAX_ATTACKERS}, () => {
    const g = new THREE.Group()
    g.visible = false
    const variants = {}
    for (const vk of VARIANT_KEYS) {
      const vg = buildAttackerVariant(vk)
      variants[vk] = vg
      g.add(vg)
    }
    g.userData.variants = variants
    g.userData.activeVariant = 'humanoid'
    g.userData.targetPos = new THREE.Vector3()
    scene.add(g)
    return g
  })
  let activeAttackerCount = 0

  // 7 playable node floor markers + wall-mounted cabinet meshes (clear of center floor & props)
  const CABINET_WALL_POSES = {
    hall: {x: -3.2, z: -6.85, ry: 0},
    'hall-fork': {x: -1.4, z: -6.85, ry: 0},
    'tribute-door': {x: 4.0, z: -6.85, ry: 0},
    spine: {x: 2.8, z: 6.85, ry: Math.PI},
    'corner-a': {x: -5.0, z: 6.85, ry: Math.PI},
    'corner-b': {x: 5.0, z: 6.85, ry: Math.PI},
    mouth: {x: 7.85, z: -2.2, ry: -Math.PI / 2},
  }
  const nodeMarkers = new Map()
  const cabinetMeshes = new Map()
  const markerGeo = track(new THREE.RingGeometry(0.32, 0.44, 24))
  const cabGeo = track(new THREE.BoxGeometry(0.55, 0.65, 0.28))

  for (const node of BASEMENT_NODES) {
    const markerMat = track(new THREE.MeshBasicMaterial({color: '#5a6b82', side: THREE.DoubleSide, transparent: true, opacity: 0.45}))
    const ring = new THREE.Mesh(markerGeo, markerMat)
    ring.rotation.x = -Math.PI / 2
    ring.position.set(node.x, 0.02, node.z)
    scene.add(ring)
    nodeMarkers.set(node.id, ring)

    const cabMat = track(new THREE.MeshStandardMaterial({color: '#5a4a38', emissive: '#1e160d', roughness: 0.72}))
    const cab = new THREE.Mesh(cabGeo, cabMat)
    const wallPose = CABINET_WALL_POSES[node.id] || {x: node.x, z: node.z >= 0 ? 6.85 : -6.85, ry: node.z >= 0 ? Math.PI : 0}
    cab.position.set(wallPose.x, 1.25, wallPose.z)
    cab.rotation.y = wallPose.ry
    cab.userData.basementBox = node.id
    scene.add(cab)
    cabinetMeshes.set(node.id, cab)
  }

  // Boss monster container state (declared early so visual modules can read monsterMat safely)
  let monsterRoot = null
  let monsterMat = null
  let monsterFallbackGeo = null
  let monsterCloneGeo = null
  let monsterHauntId = null
  let monsterKidMode = false
  let monsterStyleKey = 'default'
  let monsterAge = 0
  let monsterPos = new THREE.Vector3(0, 0, 0.2)
  let monsterTargetPos = new THREE.Vector3(0, 0, 0.2)
  let monsterLoadToken = 0
  const bodyGeoCache = new Map()

  // Steps 1-16 visual enhancement modules
  const greebles = createBasementGreebles({scene, lean, cabinetMeshes, exitGroup})
  const surfaces = createBasementSurfaces({scene, renderer, lean, greebles})
  const debrisFx = createBasementDebrisFx({
    scene, lean,
    windowAnchors: surfaces.windowAnchors,
    monsterMatGetter: () => monsterMat,
  })
  const atmosphere = createBasementAtmosphere({
    scene, renderer, lean,
    windowAnchors: surfaces.windowAnchors,
    crtLightInfo: greebles.getCrtLightInfo(),
    bulbPos: [0, 2.82, 0],
    onSkyboxEnv: tex => surfaces.setSkyboxEnv(tex),
  })
  const cinematicCam = createCinematicHorrorCamera()
  let cinematicLocked = false
  let lastSidestepDir = 0
  let bulbSwingAge = 0
  let lastMoveSpeed = 0

  // Procedural Round-Evolving Maze (persistent 3x3 hub + HIVE v4 mutation loop)
  function applyMazeMutationLook(layout) {
    const mut = layout?.mutations
    if (!mut) return
    surfaces.setWallMutationStyle({wallTint: mut.wallTint, displacementBoost: mut.displacementBoost})
    bodycam?.setFogDensityScale?.(mut.fogDensityScale)
  }
  const maze3d = createBasementMaze3D({
    scene, lean,
    onCameraShake: s => cinematicCam.triggerRecoil(s),
  })
  const mazeCtrl = createMazeRoundController({
    runSeed: 101,
    kidMode: false,
    onTransition: ({reason, hubState, layout}) => {
      if (reason === 'intermission_rebuild' || reason === 'reset_run') {
        maze3d.buildOuterMaze(layout, hubState, {animateShift: reason === 'intermission_rebuild'})
        applyMazeMutationLook(layout)
        debrisFx.resetFractures()
      } else {
        maze3d.setHubState(hubState)
      }
    },
  })
  maze3d.buildOuterMaze(mazeCtrl.getLayout(), mazeCtrl.getHubState(), {animateShift: false})
  applyMazeMutationLook(mazeCtrl.getLayout())

  bodycam?.setLeanMode?.(lean)
  bodycam?.setDynamicObjectsGetter?.(() => {
    const arr = []
    if (monsterRoot?.visible) arr.push(monsterRoot)
    for (let i = 0; i < activeAttackerCount; i++) {
      if (attackerPool[i]?.visible) arr.push(attackerPool[i])
    }
    const p = greebles.getPendantGroup?.()
    if (p && p.visible) arr.push(p)
    const shards = debrisFx.getActiveShardMeshes()
    for (let i = 0; i < shards.length; i++) arr.push(shards[i])
    return arr
  })

  const visualFeatures = {...VISUAL_FEATURES_DEFAULT}
  function applyVisualFeatures() {
    const greebOn = Boolean(visualFeatures.greebling)
    greebles.setEnabled(greebOn)
    legacyPropsGroup.visible = !greebOn
    legacyBulbGroup.visible = !greebOn

    const dispOn = Boolean(visualFeatures.displacement)
    surfaces.setDisplacementEnabled(dispOn)
    legacyShellGroup.visible = !dispOn

    surfaces.setAnisotropicEnabled(Boolean(visualFeatures.anisotropic))
    debrisFx.setDebrisEnabled(Boolean(visualFeatures.instancedDebris))
    atmosphere.setScatteringEnabled(Boolean(visualFeatures.atmosphericScattering))
    atmosphere.setSkyboxEnabled(Boolean(visualFeatures.hdriSkybox))
    debrisFx.setSssEnabled(Boolean(visualFeatures.subsurfaceScattering))
    atmosphere.setShaftsEnabled(Boolean(visualFeatures.volumetricShafts))
    bodycam?.setHdrBloomEnabled?.(Boolean(visualFeatures.hdrBloom))
    debrisFx.setVoronoiEnabled(Boolean(visualFeatures.voronoiFracture))
    bodycam?.setMotionBlurEnabled?.(Boolean(visualFeatures.motionBlur))
    bodycam?.setAcesLinearEnabled?.(Boolean(visualFeatures.acesToneMapping))
    atmosphere.setPlanarEnabled(Boolean(visualFeatures.planarReflections))
    bodycam?.setVolumetricFogEnabled?.(Boolean(visualFeatures.volumetricFog))
    atmosphere.setParticlesEnabled(Boolean(visualFeatures.gpuParticles))
    cinematicCam.setEnabled(Boolean(visualFeatures.cinematicCamera))
  }
  function setVisualFeature(key, on) {
    if (!(key in visualFeatures)) return false
    visualFeatures[key] = Boolean(on)
    applyVisualFeatures()
    return true
  }
  function setAllVisualFeatures(on) {
    for (const k of Object.keys(visualFeatures)) visualFeatures[k] = Boolean(on)
    applyVisualFeatures()
  }
  applyVisualFeatures()

  function clearMonster() {
    if (monsterRoot) {
      monsterRoot.removeFromParent()
      monsterRoot = null
    }
    if (monsterFallbackGeo) {
      monsterFallbackGeo.dispose()
      monsterFallbackGeo = null
    }
    if (monsterCloneGeo) {
      monsterCloneGeo.dispose()
      monsterCloneGeo = null
    }
    if (monsterMat) {
      monsterMat.dispose()
      monsterMat = null
    }
  }

  async function spawnBoss(hauntId, {kidMode = false, style = null} = {}) {
    const styleKey = style?.presetId || 'default'
    if (monsterHauntId === hauntId && monsterKidMode === kidMode && monsterStyleKey === styleKey && monsterRoot) {
      return
    }
    const token = ++monsterLoadToken
    monsterHauntId = hauntId
    monsterKidMode = kidMode
    monsterStyleKey = styleKey
    clearMonster()
    if (!hauntId) return

    const assetId = resolveHauntAssetId(hauntId)
    monsterMat = createHauntMonsterMaterial(hauntId, {kidMode, style})
    const look = monsterMat.userData.hauntLook
    const targetH = Math.min(2.75, Math.max(1.4, look.height || 2.1))

    // Fallback silhouette while GLB parses (or in headless tests)
    monsterFallbackGeo = new THREE.CapsuleGeometry(0.42, Math.max(0.6, targetH - 0.85), 6, 12)
    const fallback = new THREE.Mesh(monsterFallbackGeo, monsterMat)
    fallback.position.y = targetH * 0.5
    const wrap = new THREE.Group()
    wrap.add(fallback)
    wrap.position.copy(monsterPos)
    scene.add(wrap)
    monsterRoot = wrap

    if (!loader || typeof document === 'undefined' || !document.getElementById(assetId)) return
    try {
      let geo = bodyGeoCache.get(assetId)
      if (!geo) {
        geo = await loadBody({THREE, loader, bytesOf, id: assetId})
        bodyGeoCache.set(assetId, geo)
      }
      if (token !== monsterLoadToken) return
      const cloneGeo = geo.clone()
      if (monsterFallbackGeo) {
        monsterFallbackGeo.dispose()
        monsterFallbackGeo = null
      }
      monsterCloneGeo = cloneGeo
      const rigged = bindActor(THREE, cloneGeo, monsterMat, hauntId, 2, bytesOf)
      const mesh = rigged.mesh || rigged
      mesh.scale.setScalar(targetH)
      wrap.clear()
      wrap.add(mesh)
      wrap.userData.rigged = rigged
      wrap.userData.monsterHauntId = hauntId
    } catch {
      // Keep fallback capsule if a specific GLB fails to decode.
    }
  }

  // Pooled 48-piece StyleDebris InstancedMesh (ALL-STOP freezes, KidMode filters gore)
  const DEBRIS_COUNT = 48
  const debrisGeo = track(new THREE.BoxGeometry(0.14, 0.14, 0.14))
  const debrisMat = track(new THREE.MeshStandardMaterial({color: '#ffe57f', roughness: 0.65}))
  const debrisMesh = new THREE.InstancedMesh(debrisGeo, debrisMat, DEBRIS_COUNT)
  debrisMesh.frustumCulled = false
  debrisMesh.count = 0
  scene.add(debrisMesh)
  const debrisPool = Array.from({length: DEBRIS_COUNT}, () => ({
    active: false, life: 0, maxLife: 1, x: 0, y: 0, z: 0, vx: 0, vy: 0, vz: 0, rx: 0, ry: 0, gravity: 6,
  }))
  const dummy = new THREE.Object3D()

  function triggerDebris(hitReaction = 'sparkle_poof', origin = null) {
    const kidMode = Boolean(bodycam?.settings?.kidMode)
    let spec = DEBRIS_STYLES[hitReaction] || DEBRIS_STYLES.sparkle_poof
    if (kidMode && !spec.kidSafe) spec = DEBRIS_STYLES.sparkle_poof
    debrisMat.color.set(spec.color)
    const ox = origin?.x ?? monsterPos.x
    const oy = origin?.y ?? 1.25
    const oz = origin?.z ?? monsterPos.z
    for (let i = 0; i < DEBRIS_COUNT; i++) {
      const p = debrisPool[i]
      const ang = (i / DEBRIS_COUNT) * Math.PI * 2 + (i % 5) * 0.31
      const spd = spec.spread * (0.45 + ((i * 37) % 100) / 140)
      p.active = true
      p.life = 0
      p.maxLife = 0.75 + ((i * 19) % 50) / 70
      p.x = ox; p.y = oy; p.z = oz
      p.vx = Math.cos(ang) * spd
      p.vy = 1.6 + ((i * 23) % 100) / 40
      p.vz = Math.sin(ang) * spd
      p.rx = i * 0.5; p.ry = i * 0.3
      p.gravity = spec.gravity
    }
    debrisMesh.count = DEBRIS_COUNT
  }

  function updateDebris(dt, frozen) {
    if (frozen || debrisMesh.count === 0) return
    let alive = 0
    for (let i = 0; i < DEBRIS_COUNT; i++) {
      const p = debrisPool[i]
      if (!p.active) continue
      p.life += dt
      if (p.life >= p.maxLife) { p.active = false; continue }
      p.vy -= p.gravity * dt
      p.x += p.vx * dt
      p.y += p.vy * dt
      p.z += p.vz * dt
      if (p.y < 0.08) { p.y = 0.08; p.vy *= -0.35; p.vx *= 0.7; p.vz *= 0.7 }
      const s = 1 - p.life / p.maxLife
      dummy.position.set(p.x, p.y, p.z)
      dummy.rotation.set(p.rx + p.life * 4, p.ry + p.life * 3, 0)
      dummy.scale.setScalar(Math.max(0.01, s))
      dummy.updateMatrix()
      debrisMesh.setMatrixAt(i, dummy.matrix)
      alive++
    }
    debrisMesh.instanceMatrix.needsUpdate = true
    if (alive === 0) debrisMesh.count = 0
  }

  function resetPlayerPose() {
    player.x = -4.8
    player.y = 0
    player.z = -3.2
    player.yaw = -Math.PI * 0.72
    player.pitch = -0.04
    player.sidestepT = 0
    player.sidestepDir = 0
    cinematicLocked = false
    cinematicCam.reset()
  }

  function sidestep(dir = 'left') {
    if (dir === 'left') player.sidestepDir = -1
    else if (dir === 'right') player.sidestepDir = 1
    else player.sidestepDir = dir >= 0 ? 1 : -1
    lastSidestepDir = player.sidestepDir
    player.sidestepT = 0.22
  }

  function nearExit() {
    return Math.hypot(player.x - BASEMENT_BOUNDS.exitPos.x, player.z - BASEMENT_BOUNDS.exitPos.z) <= BASEMENT_BOUNDS.exitRadius
  }

  function syncState(state) {
    if (!state) return
    if (bodycam) {
      if (Boolean(state.kidMode) !== Boolean(bodycam.settings.kidMode)) {
        bodycam.setKidMode(Boolean(state.kidMode))
      }
      hemiLight.intensity = state.kidMode ? 2.9 : 2.2
      bulbLight.intensity = state.kidMode ? 9.5 : 8.5
      fillLightA.intensity = state.kidMode ? 3.2 : 2.4
      fillLightB.intensity = state.kidMode ? 3.2 : 2.4
      scene.fog.density = state.kidMode ? 0.02 : 0.035
      scene.background.set(state.kidMode ? '#313a48' : '#181c24')
    }
    const preset = bodycam?.getActivePreset() || null
    if (state.hauntType) {
      spawnBoss(state.hauntType, {kidMode: Boolean(state.kidMode), style: preset})
    }
    if (monsterMat?.userData?.setKidMode) {
      monsterMat.userData.setKidMode(Boolean(state.kidMode))
    }
    const bossPresent = state.monsterPresent !== undefined ? Boolean(state.monsterPresent) : Boolean(state.monsterNode)
    if (monsterRoot) {
      monsterRoot.visible = bossPresent
    }
    if (bossPresent && state.monsterNode) {
      const p = nodePosition(state.monsterNode)
      monsterTargetPos.set(p.x, 0, p.z)
    }

    // Update visible 3D attacker pool
    const enemies = Array.isArray(state.enemies) ? state.enemies : []
    activeAttackerCount = Math.min(MAX_ATTACKERS, enemies.length)
    attackerBodyMat.color.set(state.kidMode ? '#6d7fa8' : '#6d3030')
    attackerBodyMat.emissive.set(state.kidMode ? '#1b2436' : '#280a0a')
    for (let i = 0; i < MAX_ATTACKERS; i++) {
      const mesh = attackerPool[i]
      if (i >= activeAttackerCount) {
        mesh.visible = false
        continue
      }
      const e = enemies[i]
      const vk = classifyAttackerKind(e.kind)
      const variants = mesh.userData.variants
      if (variants && mesh.userData.activeVariant !== vk) {
        for (const [key, vg] of Object.entries(variants)) vg.visible = key === vk
        mesh.userData.activeVariant = vk
      } else if (variants && !mesh.visible) {
        for (const [key, vg] of Object.entries(variants)) vg.visible = key === vk
      }
      const p = nodePosition(e.nodeId)
      const ang = i * 2.1
      const ox = p.x + Math.cos(ang) * 0.85
      const oz = p.z + Math.sin(ang) * 0.85
      mesh.userData.targetPos.set(ox, 0, oz)
      if (!mesh.visible) mesh.position.set(ox, 0, oz)
      mesh.visible = true
    }

    // Highlight current player node, boss node, and attacker nodes
    const enemyNodes = new Set(enemies.map(e => e.nodeId))
    const unopened = new Set((state.boxes || []).filter(b => b.state === 'UNOPENED').map(b => b.nodeId))
    for (const [nid, ring] of nodeMarkers) {
      ring.material.color.set(
        nid === state.nodeId ? '#68ff9e'
          : (bossPresent && nid === state.monsterNode) ? '#ff5555'
            : enemyNodes.has(nid) ? '#f59e0b'
              : '#5a6b82'
      )
      ring.material.opacity = nid === state.nodeId ? 0.85 : 0.4
    }
    for (const [nid, cab] of cabinetMeshes) {
      cab.material.emissive.set(unopened.has(nid) ? '#553a14' : '#0a0806')
    }
    greebles.syncState(state)
    debrisFx.syncState(state)
    atmosphere.syncState(state)
    mazeCtrl.setKidMode(Boolean(state.kidMode))
    maze3d.setKidMode(Boolean(state.kidMode))
    applyMazeMutationLook(mazeCtrl.getLayout())
  }

  function update(dt, {camera, keys, frozen = false} = {}) {
    const stepDt = Math.max(0, Math.min(0.05, dt || 0))
    if (!frozen) {
      // Standard non-AR WASD + Arrow movement
      let moveZ = 0, moveX = 0
      if (keys?.has('KeyW') || keys?.has('ArrowUp')) moveZ += 1
      if (keys?.has('KeyS') || keys?.has('ArrowDown')) moveZ -= 1
      if (keys?.has('KeyA') || keys?.has('ArrowLeft')) moveX -= 1
      if (keys?.has('KeyD') || keys?.has('ArrowRight')) moveX += 1
      const speed = 3.8
      const sinY = Math.sin(player.yaw), cosY = Math.cos(player.yaw)
      const len = Math.hypot(moveX, moveZ) || 1
      const fx = -sinY, fz = -cosY, rx = cosY, rz = -sinY
      const nextX = player.x + ((fx * moveZ + rx * moveX) / len) * speed * stepDt
      const nextZ = player.z + ((fz * moveZ + rz * moveX) / len) * speed * stepDt
      const res = maze3d.resolveMovement(player.x, player.z, nextX, nextZ, 0.36)
      player.x = res.x
      player.z = res.z
      if (player.sidestepT > 0) {
        player.sidestepT = Math.max(0, player.sidestepT - stepDt)
        const sRes = maze3d.resolveMovement(
          player.x, player.z,
          player.x + rx * player.sidestepDir * 6.5 * stepDt,
          player.z + rz * player.sidestepDir * 6.5 * stepDt,
          0.36
        )
        player.x = sRes.x
        player.z = sRes.z
      } else {
        lastSidestepDir = 0
      }
      lastMoveSpeed = (moveX !== 0 || moveZ !== 0) ? speed : 0
      const targetElev = maze3d.getElevationAt(player.x, player.z)
      player.y += (targetElev - player.y) * Math.min(1, stepDt * 10.0)
      mazeCtrl.recordPlayerPos(player.x, player.z, stepDt, false)
      if (mazeCtrl.checkHubReturn(player.x, player.z)) {
        // Player extracted back into Main Basement Center!
        player.x = Math.max(BASEMENT_BOUNDS.minX, Math.min(BASEMENT_BOUNDS.maxX, player.x))
        player.z = Math.max(BASEMENT_BOUNDS.minZ, Math.min(BASEMENT_BOUNDS.maxZ, player.z))
      }

      // Subtle <= 0.6 Hz swinging pendant lamp
      bulbSwingAge += stepDt
      const bulbAngle = Math.sin(bulbSwingAge * 1.15) * (bodycam?.settings?.kidMode ? 0.025 : 0.065)
      const pGrp = greebles.getPendantGroup?.()
      if (pGrp) pGrp.rotation.z = bulbAngle
      atmosphere.update(stepDt, {frozen: false, bulbAngle})
      maze3d.update(stepDt, {frozen: false})

      // Smooth monster node patrol movement
      monsterAge += stepDt
      monsterPos.lerp(monsterTargetPos, Math.min(1, stepDt * 1.8))
      if (monsterRoot) {
        monsterRoot.position.copy(monsterPos)
        monsterRoot.lookAt(player.x, 0, player.z)
        const rigged = monsterRoot.userData.rigged
        if (rigged && typeof poseMonster === 'function') {
          const moving = monsterPos.distanceTo(monsterTargetPos) > 0.15 ? 1 : 0.2
          poseMonster(rigged, monsterAge, moving, 0)
        }
      }
      // Smooth attacker movement
      for (let i = 0; i < activeAttackerCount; i++) {
        const am = attackerPool[i]
        if (!am.visible) continue
        am.position.lerp(am.userData.targetPos, Math.min(1, stepDt * 3.0))
        am.lookAt(player.x, 0, player.z)
      }
      // Subtle <= 3 Hz bulb hum (photosensitive-safe)
      const hum = 1 - 0.05 * (0.5 + 0.5 * Math.sin(Math.floor(monsterAge * 3) * 1.9))
      bulbLight.intensity = (bodycam?.settings?.kidMode ? 9.5 : 8.5) * hum
    }

    if (camera) {
      const mDist = monsterRoot?.visible ? Math.hypot(player.x - monsterPos.x, player.z - monsterPos.z) : 99
      const camOut = cinematicCam.apply(stepDt, {
        baseX: player.x,
        baseY: player.y + BASEMENT_BOUNDS.eyeHeight,
        baseZ: player.z,
        baseYaw: player.yaw,
        basePitch: player.pitch,
        moveSpeed: frozen ? 0 : lastMoveSpeed,
        sidestepDir: frozen ? 0 : lastSidestepDir,
        monsterDist: mDist,
        kidMode: Boolean(bodycam?.settings?.kidMode),
        frozen,
        locked: cinematicLocked,
      })
      camera.fov = camOut.fov
      camera.near = 0.08
      camera.far = 60
      camera.rotation.order = 'YXZ'
      camera.rotation.set(camOut.pitch, camOut.yaw, camOut.roll)
      camera.position.set(camOut.x, camOut.y, camOut.z)
      camera.updateMatrixWorld()
      camera.updateProjectionMatrix()
      camera.getWorldDirection(forward)
      right.crossVectors(forward, camera.up).normalize()
      camQuat.copy(camera.quaternion)
      eyePos.copy(camera.position)

      flashlight.position.copy(eyePos).addScaledVector(right, 0.18)
      flashTarget.position.copy(eyePos).addScaledVector(forward, 6.0)
      if (monsterMat?.userData?.setTorch) {
        monsterMat.userData.setTorch(eyePos, forward)
        monsterMat.userData.setAge(monsterAge)
      }
    }

    bodycam?.tick(stepDt, {frozen})
    greebles.update(stepDt, {frozen})
    debrisFx.update(stepDt, {frozen, torchPosIn: eyePos, torchDirIn: forward})
    if (frozen) {
      atmosphere.update(0, {frozen: true, bulbAngle: greebles.getPendantGroup?.()?.rotation?.z || 0})
      maze3d.update(0, {frozen: true})
    }
    updateDebris(stepDt, frozen)
    return {x: player.x, z: player.z, quat: camQuat}
  }

  function setCameraPose({x, y, z, yaw, pitch, lockCinematic = true} = {}) {
    if (Number.isFinite(x)) player.x = x
    if (Number.isFinite(y)) player.y = y
    if (Number.isFinite(z)) player.z = z
    if (Number.isFinite(yaw)) player.yaw = yaw
    if (Number.isFinite(pitch)) player.pitch = Math.max(-1.2, Math.min(1.2, pitch))
    cinematicLocked = Boolean(lockCinematic)
  }

  function turn(dx, dy, sens = 0.0032) {
    player.yaw -= dx * sens
    player.pitch = Math.max(-1.2, Math.min(1.2, player.pitch - dy * sens))
  }

  let lastRenderStamp = 0
  let emaFrameMs = 16.67
  const perfStats = {calls: 0, triangles: 0, lines: 0, points: 0, geometries: 0, textures: 0, programs: 0, frameMs: 16.67, fps: 60}

  function render(r, camera) {
    const t0 = typeof performance !== 'undefined' ? performance.now() : Date.now()
    if (lastRenderStamp > 0) {
      const dtMs = t0 - lastRenderStamp
      if (dtMs > 0.2 && dtMs < 500) emaFrameMs = emaFrameMs * 0.9 + dtMs * 0.1
    }
    lastRenderStamp = t0
    if (visualFeatures.planarReflections) {
      atmosphere.renderPlanarReflection(r, camera, [surfaces.displacedFloor, legacyFloor])
    }
    if (bodycam) {
      bodycam.render(scene, camera)
      const s = bodycam.getLastSceneStats()
      perfStats.calls = s.calls
      perfStats.triangles = s.triangles
      perfStats.lines = s.lines
      perfStats.points = s.points
      perfStats.geometries = s.geometries
      perfStats.textures = s.textures
      perfStats.programs = s.programs
    } else {
      r.render(scene, camera)
      perfStats.calls = r.info?.render?.calls ?? 0
      perfStats.triangles = r.info?.render?.triangles ?? 0
      perfStats.lines = r.info?.render?.lines ?? 0
      perfStats.points = r.info?.render?.points ?? 0
      perfStats.geometries = r.info?.memory?.geometries ?? 0
      perfStats.textures = r.info?.memory?.textures ?? 0
      perfStats.programs = r.info?.programs ? r.info.programs.length : 0
    }
    perfStats.frameMs = emaFrameMs
    perfStats.fps = emaFrameMs > 0 ? 1000 / emaFrameMs : 0
  }

  return {
    scene,
    bodycam,
    player,
    resetPlayerPose,
    setCameraPose,
    sidestep,
    turn,
    nearExit,
    syncState,
    spawnBoss,
    triggerDebris,
    setVisualFeature,
    setAllVisualFeatures,
    getVisualFeatures: () => ({...visualFeatures}),
    getVisualMetrics: () => ({
      ...perfStats,
      greebles: greebles.getStats(),
      surfaces: surfaces.getStats(),
      debris: debrisFx.getStats(),
      atmosphere: atmosphere.getStats(),
    }),
    fractureProp: (id, dir) => debrisFx.fractureProp(id, dir),
    fractureAll: () => debrisFx.fractureAll(),
    resetFractures: () => debrisFx.resetFractures(),
    onPlayerStrike: () => {
      cinematicCam.triggerRecoil(1.0)
      debrisFx.fractureNearest({x: player.x, z: player.z}, 3.6, forward)
    },
    triggerCameraRecoil: (s = 1.0) => cinematicCam.triggerRecoil(s),
    resolveExternalMove: (nextX, nextZ) => {
      const r = maze3d.resolveMovement(player.x, player.z, nextX, nextZ, 0.36)
      player.x = r.x; player.z = r.z
      return r
    },
    getMazeState: () => mazeCtrl.getState(),
    startMazeRound: () => { mazeCtrl.startRound(); return mazeCtrl.getState() },
    triggerMazeExtraction: () => { mazeCtrl.triggerExtraction(); return mazeCtrl.getState() },
    snapMazeDoorsOpen: on => maze3d.snapDoorsOpen(on),
    advanceRound: () => {
      player.x = Math.max(BASEMENT_BOUNDS.minX, Math.min(BASEMENT_BOUNDS.maxX, player.x))
      player.z = Math.max(BASEMENT_BOUNDS.minZ, Math.min(BASEMENT_BOUNDS.maxZ, player.z))
      mazeCtrl.advanceRoundNow()
      return mazeCtrl.getState()
    },
    runMazeRebuildCycle: () => {
      mazeCtrl.startRound()
      mazeCtrl.triggerExtraction()
      mazeCtrl.advanceRoundNow()
      return mazeCtrl.getState()
    },
    resetMazeRun: seed => { mazeCtrl.resetRun(seed); return mazeCtrl.getState() },
    update,
    render,
    getMonsterInfo: () => ({hauntId: monsterHauntId, visible: Boolean(monsterRoot?.visible), pos: monsterPos.clone(), targetPos: monsterTargetPos.clone(), attackerCount: activeAttackerCount}),
    getBounds: () => BASEMENT_BOUNDS,
    dispose() {
      maze3d.dispose()
      atmosphere.dispose()
      debrisFx.dispose()
      surfaces.dispose()
      greebles.dispose()
      clearMonster()
      disposeSkinTextureCache()
      bodycam?.dispose()
      for (const g of bodyGeoCache.values()) g.dispose?.()
      bodyGeoCache.clear()
      for (const d of disposables) {
        try { d.dispose?.() } catch { /* ignore */ }
      }
      disposables.length = 0
    },
  }
}
