// 3D Modular Round-Evolving Maze Assembler, 4 Cardinal Hydraulic Bulkhead Doors,
// Zero-Leak Round Teardown, Watertight Sliding Collision, Elevation Steps,
// Procedural Structural Shift Audio & Bulkhead Dust Burst FX.
// Zero network fetches; ALL-STOP (`frozen === true`) freezes all door motion, lights, audio & dust.

import {THREE} from '../stage.js'
import {
  MAZE_CELL_SIZE,
  HUB_STATES,
  CARDINAL_DIRS,
  CARDINAL_DOORS,
  DIR_DELTA,
  DOOR_HALF_WIDTH,
  DOOR_HEIGHT,
  HUB_HALF_WORLD,
  isHubCell,
  worldToGrid,
  cellKey,
} from './basement-maze-gen.js'

const WALL_HEIGHT = 3.4
const HALF_CELL = MAZE_CELL_SIZE * 0.5

function makeCorridorTex(track, kind = 'wall', size = 256) {
  if (typeof document === 'undefined' || !document.createElement) return null
  const c = document.createElement('canvas')
  c.width = c.height = size
  const g = c.getContext('2d')
  if (kind === 'wall') {
    g.fillStyle = '#5a5853'
    g.fillRect(0, 0, size, size)
    for (let row = 0; row < 8; row++) {
      const y = (row * size) / 8
      const off = (row % 2) * (size / 8)
      for (let col = -1; col < 5; col++) {
        const x = col * (size / 4) + off
        g.fillStyle = (row + col) % 2 ? '#66635c' : '#53504a'
        g.fillRect(x + 2, y + 2, size / 4 - 4, size / 8 - 4)
      }
    }
    // Damp grime + industrial seam stripes
    const gr = g.createLinearGradient(0, 0, 0, size)
    gr.addColorStop(0, 'rgba(20,24,28,0.42)')
    gr.addColorStop(0.5, 'rgba(20,24,28,0.06)')
    gr.addColorStop(1, 'rgba(18,16,14,0.52)')
    g.fillStyle = gr; g.fillRect(0, 0, size, size)
  } else {
    g.fillStyle = '#474c54'
    g.fillRect(0, 0, size, size)
    g.strokeStyle = '#2d3138'
    g.lineWidth = 3
    for (let i = 0; i <= 4; i++) {
      const p = (i * size) / 4
      g.beginPath(); g.moveTo(p, 0); g.lineTo(p, size); g.stroke()
      g.beginPath(); g.moveTo(0, p); g.lineTo(size, p); g.stroke()
    }
    for (let i = 0; i < 420; i++) {
      g.fillStyle = i % 2 ? 'rgba(255,255,255,0.05)' : 'rgba(0,0,0,0.08)'
      g.fillRect((i * 67) % size, (i * 113) % size, 3, 3)
    }
  }
  const tex = track(new THREE.CanvasTexture(c))
  tex.colorSpace = THREE.SRGBColorSpace
  tex.wrapS = tex.wrapT = THREE.RepeatWrapping
  return tex
}

function makeWarningStripeTex(track) {
  if (typeof document === 'undefined' || !document.createElement) return null
  const c = document.createElement('canvas')
  c.width = 256; c.height = 64
  const g = c.getContext('2d')
  g.fillStyle = '#d4a11e'; g.fillRect(0, 0, 256, 64)
  g.fillStyle = '#181a1f'
  for (let x = -64; x < 320; x += 32) {
    g.beginPath(); g.moveTo(x, 64); g.lineTo(x + 16, 64); g.lineTo(x + 80, 0); g.lineTo(x + 64, 0); g.closePath(); g.fill()
  }
  const tex = track(new THREE.CanvasTexture(c))
  tex.colorSpace = THREE.SRGBColorSpace
  return tex
}

// Lazy procedural Web Audio synthesizer for bulkhead seal, structural shifting rumble, and recall chime
function createShiftAudio() {
  let ctx = null
  function ensureCtx() {
    if (ctx || typeof globalThis.AudioContext !== 'function') return ctx
    try { ctx = new globalThis.AudioContext() } catch { return null }
    return ctx
  }
  function playShift() {
    const a = ensureCtx()
    if (!a || a.state === 'suspended') return
    try {
      const now = a.currentTime
      const len = Math.floor(a.sampleRate * 1.1)
      const buf = a.createBuffer(1, len, a.sampleRate)
      const d = buf.getChannelData(0)
      let last = 0
      for (let i = 0; i < len; i++) {
        const white = Math.random() * 2 - 1
        last = (last + 0.02 * white) / 1.02
        const env = Math.sin((i / len) * Math.PI)
        d[i] = last * 3.0 * env
      }
      const src = a.createBufferSource(); src.buffer = buf
      const lp = a.createBiquadFilter(); lp.type = 'lowpass'; lp.frequency.setValueAtTime(140, now)
      const g = a.createGain(); g.gain.setValueAtTime(0.28, now); g.gain.exponentialRampToValueAtTime(0.001, now + 1.1)
      src.connect(lp); lp.connect(g); g.connect(a.destination); src.start(now)
    } catch { /* ignore headless audio blocks */ }
  }
  function playRecall() {
    const a = ensureCtx()
    if (!a || a.state === 'suspended') return
    try {
      const now = a.currentTime
      const osc = a.createOscillator(); osc.type = 'sine'
      osc.frequency.setValueAtTime(440, now)
      osc.frequency.setValueAtTime(587.3, now + 0.14)
      const g = a.createGain()
      g.gain.setValueAtTime(0.09, now)
      g.gain.exponentialRampToValueAtTime(0.001, now + 0.45)
      osc.connect(g); g.connect(a.destination)
      osc.start(now); osc.stop(now + 0.48)
    } catch { /* ignore */ }
  }
  return {playShift, playRecall, dispose: () => { try { ctx?.close?.() } catch { /* ignore */ } ctx = null }}
}

export function createBasementMaze3D({scene, lean = false, onCameraShake = null} = {}) {
  const persistent = []
  const trackP = x => { if (x) persistent.push(x); return x }
  const audio = createShiftAudio()

  // Persistent shared geometries & textures (NEVER recreated per round -> exact 0 WebGL leaks!)
  const wallTex = makeCorridorTex(trackP, 'wall', lean ? 128 : 256)
  const floorTex = makeCorridorTex(trackP, 'floor', lean ? 128 : 256)
  const stripeTex = makeWarningStripeTex(trackP)

  const unitBoxGeo = trackP(new THREE.BoxGeometry(1, 1, 1))
  const unitFloorGeo = trackP(new THREE.PlaneGeometry(MAZE_CELL_SIZE, MAZE_CELL_SIZE, 1, 1))
  unitFloorGeo.rotateX(-Math.PI * 0.5)
  const unitCeilGeo = trackP(new THREE.PlaneGeometry(MAZE_CELL_SIZE, MAZE_CELL_SIZE, 1, 1))
  unitCeilGeo.rotateX(Math.PI * 0.5)
  const unitWallGeo = trackP(new THREE.BoxGeometry(MAZE_CELL_SIZE, WALL_HEIGHT, 0.24))
  const unitPipeGeo = trackP(new THREE.CylinderGeometry(0.055, 0.055, MAZE_CELL_SIZE, lean ? 6 : 10))
  unitPipeGeo.rotateZ(Math.PI * 0.5)
  const pedestalGeo = trackP(new THREE.CylinderGeometry(0.32, 0.48, 1.05, lean ? 8 : 14))
  const orbGeo = trackP(new THREE.OctahedronGeometry(0.28, 0))
  const ribGeo = trackP(new THREE.BoxGeometry(0.16, WALL_HEIGHT, 0.34))

  // Persistent shared materials (mutated in-place by HIVE v4 themes; zero material leaks)
  const doorSteelMat = trackP(new THREE.MeshStandardMaterial({color: '#5a6370', roughness: 0.46, metalness: 0.72}))
  const doorFrameMat = trackP(new THREE.MeshStandardMaterial({color: '#343a44', roughness: 0.62, metalness: 0.62}))
  const stripeMat = trackP(new THREE.MeshStandardMaterial({color: '#ffffff', map: stripeTex, roughness: 0.55}))
  const mazeWallMat = trackP(new THREE.MeshStandardMaterial({color: '#858b92', map: wallTex, roughness: 0.92, metalness: 0.06}))
  const mazeFloorMat = trackP(new THREE.MeshStandardMaterial({color: '#586068', map: floorTex, roughness: 0.88, metalness: 0.08}))
  const mazeCeilMat = trackP(new THREE.MeshStandardMaterial({color: '#2e3136', roughness: 0.95}))
  const mazeRibMat = trackP(new THREE.MeshStandardMaterial({color: '#4f5660', roughness: 0.54, metalness: 0.68}))
  const mazePipeMat = trackP(new THREE.MeshStandardMaterial({color: '#7a4d34', roughness: 0.56, metalness: 0.62}))
  const pedestalMat = trackP(new THREE.MeshStandardMaterial({color: '#3c424c', roughness: 0.48, metalness: 0.68}))
  const orbMat = trackP(new THREE.MeshStandardMaterial({color: '#6ff0da', emissive: '#4dffb8', emissiveIntensity: 1.9, roughness: 0.18}))
  const chevronMat = trackP(new THREE.MeshBasicMaterial({color: '#55ff99', transparent: true, opacity: 0.0, side: THREE.DoubleSide}))
  const chevronGeo = trackP(new THREE.PlaneGeometry(1.15, 0.24))
  chevronGeo.rotateX(-Math.PI * 0.5)

  // Persistent 4 cardinal bulkhead doors + airlock vestibules connecting hub walls to +-8.1m grid edge
  const hubDoorsGroup = new THREE.Group()
  hubDoorsGroup.name = 'hub-bulkhead-doors'
  scene.add(hubDoorsGroup)
  const doors = {}
  const doorDustSpecs = []

  for (const dir of CARDINAL_DIRS) {
    const cfg = CARDINAL_DOORS[dir]
    const dg = new THREE.Group()
    dg.position.set(cfg.hubX, 0, cfg.hubZ)
    dg.rotation.y = cfg.yaw
    hubDoorsGroup.add(dg)

    // Heavy bulkhead frame jambs, lintel, warning stripe
    const addPart = (geo, mat, sx, sy, sz, x, y, z) => {
      const m = new THREE.Mesh(geo, mat)
      m.scale.set(sx, sy, sz)
      m.position.set(x, y, z)
      m.receiveShadow = true
      dg.add(m)
      return m
    }
    addPart(unitBoxGeo, doorFrameMat, 0.22, DOOR_HEIGHT + 0.18, 0.36, -DOOR_HALF_WIDTH - 0.10, (DOOR_HEIGHT + 0.18) * 0.5, 0)
    addPart(unitBoxGeo, doorFrameMat, 0.22, DOOR_HEIGHT + 0.18, 0.36, DOOR_HALF_WIDTH + 0.10, (DOOR_HEIGHT + 0.18) * 0.5, 0)
    addPart(unitBoxGeo, doorFrameMat, DOOR_HALF_WIDTH * 2 + 0.42, 0.22, 0.40, 0, DOOR_HEIGHT + 0.11, 0)
    addPart(unitBoxGeo, stripeMat, DOOR_HALF_WIDTH * 2 + 0.20, 0.14, 0.04, 0, DOOR_HEIGHT + 0.28, 0.19)

    // Airlock steel vestibule bridging hub wall to outer +-8.1m grid seam
    const vestDepth = (dir === 'N' || dir === 'S') ? 1.25 : 0.28
    addPart(unitBoxGeo, doorFrameMat, 0.16, DOOR_HEIGHT + 0.05, vestDepth, -DOOR_HALF_WIDTH - 0.05, DOOR_HEIGHT * 0.5, -vestDepth * 0.5)
    addPart(unitBoxGeo, doorFrameMat, 0.16, DOOR_HEIGHT + 0.05, vestDepth, DOOR_HALF_WIDTH + 0.05, DOOR_HEIGHT * 0.5, -vestDepth * 0.5)
    addPart(unitBoxGeo, doorFrameMat, DOOR_HALF_WIDTH * 2 + 0.22, 0.14, vestDepth, 0, DOOR_HEIGHT + 0.06, -vestDepth * 0.5)
    addPart(unitBoxGeo, mazeFloorMat, DOOR_HALF_WIDTH * 2 + 0.20, 0.04, vestDepth, 0, 0.015, -vestDepth * 0.5)

    // Twin hydraulic sliding split-leaf doors
    const leafL = addPart(unitBoxGeo, doorSteelMat, DOOR_HALF_WIDTH, DOOR_HEIGHT, 0.14, -DOOR_HALF_WIDTH * 0.5, DOOR_HEIGHT * 0.5, 0)
    const leafR = addPart(unitBoxGeo, doorSteelMat, DOOR_HALF_WIDTH, DOOR_HEIGHT, 0.14, DOOR_HALF_WIDTH * 0.5, DOOR_HEIGHT * 0.5, 0)

    // Beacon LED indicator (Red = sealed, Green = active open, Cyan-Gold pulse = extraction recall)
    const beaconMat = trackP(new THREE.MeshBasicMaterial({color: '#ff4444'}))
    const beacon = new THREE.Mesh(unitBoxGeo, beaconMat)
    beacon.scale.set(0.32, 0.09, 0.08)
    beacon.position.set(0, DOOR_HEIGHT + 0.44, 0.20)
    dg.add(beacon)

    // Recall floor chevron strip pointing inward to center
    const chev = new THREE.Mesh(chevronGeo, chevronMat)
    chev.position.set(0, 0.032, 0.55)
    dg.add(chev)

    doors[dir] = {dir, group: dg, leafL, leafR, beaconMat, openAmt: 0, targetOpen: 0}
    doorDustSpecs.push({x: cfg.hubX, z: cfg.hubZ})
  }

  // Persistent bulkhead shift dust burst pool (zero alloc per round)
  const DUST_N = lean ? 80 : 180
  const dustPos = new Float32Array(DUST_N * 3)
  const dustVel = new Float32Array(DUST_N * 3)
  const dustGeo = trackP(new THREE.BufferGeometry())
  dustGeo.setAttribute('position', new THREE.BufferAttribute(dustPos, 3))
  const dustMat = trackP(new THREE.PointsMaterial({color: '#cfc6b6', size: 0.14, transparent: true, opacity: 0.0, depthWrite: false}))
  const dustPts = new THREE.Points(dustGeo, dustMat)
  dustPts.frustumCulled = false
  scene.add(dustPts)
  let dustTimer = 0

  function triggerShiftBurst() {
    for (let i = 0; i < DUST_N; i++) {
      const sp = doorDustSpecs[i % doorDustSpecs.length]
      dustPos[i * 3] = sp.x + (((i * 37) % 100) / 100 - 0.5) * 1.9
      dustPos[i * 3 + 1] = 0.2 + ((i * 53) % 100) / 48
      dustPos[i * 3 + 2] = sp.z + (((i * 71) % 100) / 100 - 0.5) * 1.9
      dustVel[i * 3] = (((i * 29) % 100) / 100 - 0.5) * 1.1
      dustVel[i * 3 + 1] = 0.35 + ((i * 19) % 100) / 180
      dustVel[i * 3 + 2] = (((i * 43) % 100) / 100 - 0.5) * 1.1
    }
    dustGeo.attributes.position.needsUpdate = true
    dustTimer = 1.8
    dustMat.opacity = 0.72
    onCameraShake?.(0.55)
    audio.playShift()
  }

  // Round-scoped outer maze container (cleanly torn down between rounds!)
  const outerGroup = new THREE.Group()
  outerGroup.name = 'outer-procedural-maze'
  scene.add(outerGroup)
  let currentLayout = null
  let currentHubState = HUB_STATES.INTERMISSION
  let kidMode = false
  let animAge = 0
  let roundLights = []
  let roundOrbs = []
  let roundInstanced = []

  function teardownOuterMaze() {
    for (const im of roundInstanced) {
      im.removeFromParent()
      try { im.dispose?.() } catch { /* ignore */ }
    }
    roundInstanced.length = 0
    for (const l of roundLights) l.removeFromParent()
    roundLights.length = 0
    for (const o of roundOrbs) o.removeFromParent()
    roundOrbs.length = 0
    while (outerGroup.children.length > 0) {
      outerGroup.remove(outerGroup.children[0])
    }
  }

  function buildOuterMaze(layout, hubState = HUB_STATES.INTERMISSION, {animateShift = false} = {}) {
    teardownOuterMaze()
    currentLayout = layout
    currentHubState = hubState
    if (!layout) return

    // Apply HIVE v4 compounding mutation tints
    const mut = layout.mutations || {}
    mazeWallMat.color.set(mut.wallTint || '#858b92')
    mazeFloorMat.color.set(mut.floorTint || '#586068')

    const cells = Object.values(layout.cells)
    const nCells = cells.length
    if (nCells === 0) return

    // Count modular wall panels, ribs, overhead pipes, objective rooms
    const wallMatrices = []
    const ribMatrices = []
    const pipeMatrices = []
    const objCoords = []
    const dummy = new THREE.Object3D()

    const floorIM = new THREE.InstancedMesh(unitFloorGeo, mazeFloorMat, nCells)
    const ceilIM = new THREE.InstancedMesh(unitCeilGeo, mazeCeilMat, nCells)
    floorIM.frustumCulled = false
    ceilIM.frustumCulled = false
    floorIM.receiveShadow = true

    cells.forEach((c, i) => {
      // Floor slab (with elevation step!)
      dummy.position.set(c.wx, c.elevation, c.wz)
      dummy.rotation.set(0, 0, 0)
      dummy.scale.set(1, 1, 1)
      dummy.updateMatrix()
      floorIM.setMatrixAt(i, dummy.matrix)

      // Ceiling slab
      dummy.position.set(c.wx, WALL_HEIGHT, c.wz)
      dummy.updateMatrix()
      ceilIM.setMatrixAt(i, dummy.matrix)

      // Overhead corridor pipe run
      dummy.position.set(c.wx, WALL_HEIGHT - 0.24, c.wz - 1.55)
      dummy.rotation.set(0, c.openDirs.includes('E') || c.openDirs.includes('W') ? 0 : Math.PI * 0.5, 0)
      dummy.updateMatrix()
      pipeMatrices.push(dummy.matrix.clone())

      // Outer closed walls on all non-open cardinal sides
      for (const dir of CARDINAL_DIRS) {
        if (c.openDirs.includes(dir)) continue
        const nd = DIR_DELTA[dir]
        dummy.position.set(c.wx + nd.dx * HALF_CELL, WALL_HEIGHT * 0.5, c.wz + nd.dz * HALF_CELL)
        dummy.rotation.set(0, dir === 'E' || dir === 'W' ? Math.PI * 0.5 : 0, 0)
        dummy.scale.set(1, 1, 1)
        dummy.updateMatrix()
        wallMatrices.push(dummy.matrix.clone())

        // Corner steel structural rib greebles
        dummy.position.set(
          c.wx + nd.dx * (HALF_CELL - 0.14) + (dir === 'N' || dir === 'S' ? 2.45 : 0),
          WALL_HEIGHT * 0.5,
          c.wz + nd.dz * (HALF_CELL - 0.14) + (dir === 'E' || dir === 'W' ? 2.45 : 0)
        )
        dummy.updateMatrix()
        ribMatrices.push(dummy.matrix.clone())
      }

      if (c.isObjective) objCoords.push(c)
    })
    floorIM.instanceMatrix.needsUpdate = true
    ceilIM.instanceMatrix.needsUpdate = true
    outerGroup.add(floorIM, ceilIM)
    roundInstanced.push(floorIM, ceilIM)

    const pushBatch = (geo, mat, mats) => {
      if (mats.length === 0) return
      const im = new THREE.InstancedMesh(geo, mat, mats.length)
      im.frustumCulled = false
      im.receiveShadow = true
      for (let i = 0; i < mats.length; i++) im.setMatrixAt(i, mats[i])
      im.instanceMatrix.needsUpdate = true
      outerGroup.add(im)
      roundInstanced.push(im)
    }
    pushBatch(unitWallGeo, mazeWallMat, wallMatrices)
    pushBatch(ribGeo, mazeRibMat, ribMatrices)
    pushBatch(unitPipeGeo, mazePipeMat, pipeMatrices)

    // Objective Room beacon pedestals + up to 4 dynamic corridor lights
    const lightTint = mut.lightTint || '#ffd898'
    objCoords.forEach((c, idx) => {
      const ped = new THREE.Mesh(pedestalGeo, pedestalMat)
      ped.position.set(c.wx, c.elevation + 0.525, c.wz)
      outerGroup.add(ped)
      roundOrbs.push(ped)

      const orb = new THREE.Mesh(orbGeo, orbMat)
      orb.position.set(c.wx, c.elevation + 1.48, c.wz)
      orb.userData.baseY = orb.position.y
      orb.userData.phase = idx * 1.7
      outerGroup.add(orb)
      roundOrbs.push(orb)

      if (roundLights.length < 4) {
        const pl = new THREE.PointLight('#4dffb8', 3.4, 12.0, 1.4)
        pl.position.set(c.wx, c.elevation + 2.1, c.wz)
        pl.userData.baseIntensity = 3.4
        pl.userData.phase = idx * 1.3
        outerGroup.add(pl)
        roundLights.push(pl)
      }
    })
    for (const dir of layout.activeDoors) {
      if (roundLights.length >= 4) break
      const d = CARDINAL_DOORS[dir]
      const c = layout.cells[cellKey(d.portalGx, d.portalGz)]
      if (!c) continue
      const pl = new THREE.PointLight(lightTint, 2.2, 11.0, 1.4)
      pl.position.set(c.wx, c.elevation + 2.7, c.wz)
      pl.userData.baseIntensity = 2.2
      pl.userData.phase = roundLights.length * 1.1
      outerGroup.add(pl)
      roundLights.push(pl)
    }

    syncDoorTargets()
    if (animateShift) triggerShiftBurst()
  }

  function syncDoorTargets() {
    const activeSet = new Set(currentLayout?.activeDoors || [])
    for (const dir of CARDINAL_DIRS) {
      const shouldOpen = activeSet.has(dir) && (
        currentHubState === HUB_STATES.ACTIVE_ROUND ||
        currentHubState === HUB_STATES.EXTRACTION_RETURN
      )
      doors[dir].targetOpen = shouldOpen ? 1.0 : 0.0
    }
  }

  function setHubState(nextState) {
    const prev = currentHubState
    currentHubState = nextState
    syncDoorTargets()
    if (nextState === HUB_STATES.EXTRACTION_RETURN && prev !== HUB_STATES.EXTRACTION_RETURN) {
      audio.playRecall()
    }
  }

  function canOccupy(x, z, radius = 0.36) {
    // 1. Inside Main Basement Center hub interior
    if (Math.abs(x) <= 7.58 - radius && Math.abs(z) <= 6.58 - radius) return true
    if (!currentLayout) return false

    // 2. Inside any open cardinal doorway / airlock vestibule bridging hub to grid seam +-8.1
    const activeSet = new Set(currentLayout.activeDoors || [])
    if (Math.abs(x) <= DOOR_HALF_WIDTH - radius * 0.65) {
      if (z < -6.1 && z > -8.6 && activeSet.has('N') && doors.N.openAmt > 0.55) return true
      if (z > 6.1 && z < 8.6 && activeSet.has('S') && doors.S.openAmt > 0.55) return true
    }
    if (Math.abs(z) <= DOOR_HALF_WIDTH - radius * 0.65) {
      if (x > 7.1 && x < 8.6 && activeSet.has('E') && doors.E.openAmt > 0.55) return true
      if (x < -7.1 && x > -8.6 && activeSet.has('W') && doors.W.openAmt > 0.55) return true
    }

    // 3. Inside carved outer maze cells
    const {gx, gz} = worldToGrid(x, z)
    if (isHubCell(gx, gz)) return false
    const c = currentLayout.cells[cellKey(gx, gz)]
    if (!c) return false
    const lx = x - c.wx, lz = z - c.wz
    const margin = HALF_CELL - 0.14 - radius
    if (lx < -margin && !c.openDirs.includes('W')) return false
    if (lx > margin && !c.openDirs.includes('E')) return false
    if (lz < -margin && !c.openDirs.includes('N')) return false
    if (lz > margin && !c.openDirs.includes('S')) return false
    return true
  }

  function resolveMovement(prevX, prevZ, nextX, nextZ, radius = 0.36) {
    if (canOccupy(nextX, nextZ, radius)) return {x: nextX, z: nextZ}
    if (canOccupy(nextX, prevZ, radius)) return {x: nextX, z: prevZ}
    if (canOccupy(prevX, nextZ, radius)) return {x: prevX, z: nextZ}
    // Gentle safety clamp inside hub if somehow outside while sealed
    return {x: prevX, z: prevZ}
  }

  function getElevationAt(x, z) {
    if (!currentLayout || (Math.abs(x) <= HUB_HALF_WORLD && Math.abs(z) <= HUB_HALF_WORLD)) return 0
    const {gx, gz} = worldToGrid(x, z)
    return currentLayout.cells[cellKey(gx, gz)]?.elevation || 0
  }

  function update(dt, {frozen = false} = {}) {
    if (frozen) return
    const step = Math.max(0, Math.min(0.05, Number.isFinite(dt) ? dt : 0))
    animAge += step

    // Hydraulic bulkhead door sliding (cleanly retracts into steel jamb pocket without poking through walls)
    for (const dir of CARDINAL_DIRS) {
      const d = doors[dir]
      d.openAmt += (d.targetOpen - d.openAmt) * Math.min(1, step * 5.2)
      const wScale = Math.max(0.05, 1.0 - d.openAmt * 0.94)
      d.leafL.scale.x = DOOR_HALF_WIDTH * wScale
      d.leafL.position.x = -DOOR_HALF_WIDTH + (DOOR_HALF_WIDTH * wScale) * 0.5
      d.leafR.scale.x = DOOR_HALF_WIDTH * wScale
      d.leafR.position.x = DOOR_HALF_WIDTH - (DOOR_HALF_WIDTH * wScale) * 0.5

      const isActive = (currentLayout?.activeDoors || []).includes(dir)
      if (currentHubState === HUB_STATES.EXTRACTION_RETURN && isActive) {
        const pulse = 0.5 + 0.5 * Math.sin(animAge * 6.2) // ~1 Hz recall beacon
        d.beaconMat.color.setRGB(0.25 + 0.75 * pulse, 0.95, 0.75)
      } else if (d.targetOpen > 0.5) {
        d.beaconMat.color.set('#55ff99')
      } else {
        d.beaconMat.color.set('#ff4444')
      }
    }

    // Recall chevron floor cue
    chevronMat.opacity = currentHubState === HUB_STATES.EXTRACTION_RETURN
      ? 0.35 + 0.45 * (0.5 + 0.5 * Math.sin(animAge * 6.2))
      : 0.0

    // Objective orb spin/bob
    for (const o of roundOrbs) {
      if (o.userData.baseY !== undefined) {
        o.position.y = o.userData.baseY + Math.sin(animAge * 2.2 + o.userData.phase) * 0.12
        o.rotation.y += step * 1.4
      }
    }

    // HIVE v4 flickering lights (strictly <= 2 Hz, calm in KidMode)
    const flickerOn = Boolean(currentLayout?.mutations?.flickerEnabled) && !kidMode
    for (const l of roundLights) {
      const f = flickerOn ? (0.72 + 0.28 * Math.sin(Math.floor(animAge * 2.0) * 2.3 + l.userData.phase)) : 1.0
      l.intensity = l.userData.baseIntensity * f
    }

    // Bulkhead shift dust burst animation
    if (dustTimer > 0) {
      dustTimer = Math.max(0, dustTimer - step)
      for (let i = 0; i < DUST_N; i++) {
        dustPos[i * 3] += dustVel[i * 3] * step
        dustPos[i * 3 + 1] += dustVel[i * 3 + 1] * step
        dustPos[i * 3 + 2] += dustVel[i * 3 + 2] * step
      }
      dustGeo.attributes.position.needsUpdate = true
      dustMat.opacity = (dustTimer / 1.8) * 0.72
    }
  }

  return {
    hubDoorsGroup,
    outerGroup,
    buildOuterMaze,
    teardownOuterMaze,
    setHubState,
    setKidMode: on => { kidMode = Boolean(on) },
    resolveMovement,
    getElevationAt,
    triggerShiftBurst,
    snapDoorsOpen: on => {
      const activeSet = new Set(currentLayout?.activeDoors || [])
      for (const dir of CARDINAL_DIRS) {
        const val = on && activeSet.has(dir) ? 1.0 : 0.0
        doors[dir].targetOpen = val
        doors[dir].openAmt = val
        const wScale = Math.max(0.05, 1.0 - val * 0.94)
        doors[dir].leafL.scale.x = DOOR_HALF_WIDTH * wScale
        doors[dir].leafL.position.x = -DOOR_HALF_WIDTH + (DOOR_HALF_WIDTH * wScale) * 0.5
        doors[dir].leafR.scale.x = DOOR_HALF_WIDTH * wScale
        doors[dir].leafR.position.x = DOOR_HALF_WIDTH - (DOOR_HALF_WIDTH * wScale) * 0.5
      }
    },
    update,
    dispose() {
      teardownOuterMaze()
      audio.dispose()
      hubDoorsGroup.removeFromParent()
      outerGroup.removeFromParent()
      dustPts.removeFromParent()
      for (const d of persistent) {
        try { d.dispose?.() } catch { /* ignore */ }
      }
      persistent.length = 0
    },
  }
}
