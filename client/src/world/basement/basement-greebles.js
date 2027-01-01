// Step 1 of 16: High-density procedural hardware & structural greebling for the Horror Haunt Basement.
// Adds Troll OS CRT workstation + diagnostic terminal console, exposed flanged piping, EMT conduits,
// valves, analog gauges, breaker cabinet, caged bulkhead lamps, pendant cage, riveted furnace,
// slotted-angle shelving, wall-cabinet hardware, exit bulkhead railings, and draped cable harnesses.
// Zero network fetches (all textures generated on-canvas); all repeating small fasteners batched via InstancedMesh.

import {THREE} from '../stage.js'

const TWO_PI = Math.PI * 2

function tagRole(obj, role) {
  if (!obj) return obj
  obj.userData.greebleRole = role
  return obj
}

function makeCanvas(w, h) {
  if (typeof document === 'undefined' || !document.createElement) return null
  const c = document.createElement('canvas')
  c.width = w
  c.height = h
  return c
}

function makeRustedPlateTexture(track, size = 256) {
  const c = makeCanvas(size, size)
  if (!c) return null
  const g = c.getContext('2d')
  g.fillStyle = '#6c737c'
  g.fillRect(0, 0, size, size)
  // Subtle brushed / pitted grain
  for (let i = 0; i < 900; i++) {
    const x = (i * 71) % size
    const y = (i * 131) % size
    g.fillStyle = i % 3 === 0 ? 'rgba(255,255,255,0.09)' : 'rgba(0,0,0,0.12)'
    g.fillRect(x, y, 2 + (i % 6), 2)
  }
  // Rust streaks dripping from upper seam
  for (let i = 0; i < 32; i++) {
    const x = ((i * 53 + 11) % size)
    const h = 30 + ((i * 37) % 125)
    const w = 4 + (i % 8)
    const grad = g.createLinearGradient(0, 0, 0, h)
    grad.addColorStop(0, 'rgba(162, 78, 34, 0.70)')
    grad.addColorStop(0.5, 'rgba(128, 60, 26, 0.42)')
    grad.addColorStop(1, 'rgba(98, 44, 18, 0.0)')
    g.fillStyle = grad
    g.fillRect(x, (i % 3) * 18, w, h)
  }
  // Seams & panel bevel
  g.strokeStyle = 'rgba(18, 20, 24, 0.80)'
  g.lineWidth = 4
  g.strokeRect(4, 4, size - 8, size - 8)
  g.beginPath()
  g.moveTo(0, size * 0.5); g.lineTo(size, size * 0.5)
  g.moveTo(size * 0.5, 0); g.lineTo(size * 0.5, size)
  g.stroke()
  g.strokeStyle = 'rgba(220, 226, 234, 0.25)'
  g.lineWidth = 1.5
  g.strokeRect(7, 7, size - 14, size - 14)
  const tex = track(new THREE.CanvasTexture(c))
  tex.colorSpace = THREE.SRGBColorSpace
  tex.wrapS = tex.wrapT = THREE.RepeatWrapping
  return tex
}

function makeWarningStripeTexture(track, w = 256, h = 64) {
  const c = makeCanvas(w, h)
  if (!c) return null
  const g = c.getContext('2d')
  g.fillStyle = '#d4a11e'
  g.fillRect(0, 0, w, h)
  g.fillStyle = '#1b1d20'
  for (let x = -h; x < w + h; x += 34) {
    g.beginPath()
    g.moveTo(x, h); g.lineTo(x + 17, h); g.lineTo(x + 17 + h, 0); g.lineTo(x + h, 0)
    g.closePath()
    g.fill()
  }
  g.fillStyle = 'rgba(0,0,0,0.28)'
  g.fillRect(0, 0, w, 6)
  g.fillRect(0, h - 6, w, 6)
  const tex = track(new THREE.CanvasTexture(c))
  tex.colorSpace = THREE.SRGBColorSpace
  return tex
}

function makeGaugeTexture(track, needleNorm = 0.72) {
  const s = 128
  const c = makeCanvas(s, s)
  if (!c) return null
  const g = c.getContext('2d')
  const cx = s * 0.5, cy = s * 0.5, r = s * 0.45
  g.fillStyle = '#1e2024'
  g.fillRect(0, 0, s, s)
  g.beginPath(); g.arc(cx, cy, r, 0, TWO_PI); g.fillStyle = '#e7dfd0'; g.fill()
  g.lineWidth = 4; g.strokeStyle = '#333840'; g.stroke()
  // Danger arc
  g.beginPath(); g.arc(cx, cy, r * 0.78, -0.35, 0.72); g.lineWidth = 7; g.strokeStyle = '#b91c1c'; g.stroke()
  // Dial ticks
  for (let i = 0; i <= 10; i++) {
    const a = Math.PI * 0.75 + (i / 10) * Math.PI * 1.5
    const r0 = i % 2 === 0 ? r * 0.64 : r * 0.74
    g.beginPath()
    g.moveTo(cx + Math.cos(a) * r0, cy + Math.sin(a) * r0)
    g.lineTo(cx + Math.cos(a) * r * 0.88, cy + Math.sin(a) * r * 0.88)
    g.strokeStyle = '#1c1f24'
    g.lineWidth = i % 2 === 0 ? 3 : 1.5
    g.stroke()
  }
  g.fillStyle = '#1c1f24'
  g.font = 'bold 13px monospace'
  g.textAlign = 'center'
  g.fillText('PSI', cx, cy + 28)
  // Needle
  const na = Math.PI * 0.75 + needleNorm * Math.PI * 1.5
  g.beginPath()
  g.moveTo(cx, cy)
  g.lineTo(cx + Math.cos(na) * r * 0.76, cy + Math.sin(na) * r * 0.76)
  g.strokeStyle = '#991b1b'
  g.lineWidth = 3.5
  g.stroke()
  g.beginPath(); g.arc(cx, cy, 6, 0, TWO_PI); g.fillStyle = '#1c1f24'; g.fill()
  const tex = track(new THREE.CanvasTexture(c))
  tex.colorSpace = THREE.SRGBColorSpace
  return tex
}

function makeWoodPlankTexture(track, size = 256) {
  const c = makeCanvas(size, size)
  if (!c) return null
  const g = c.getContext('2d')
  g.fillStyle = '#4f3a28'
  g.fillRect(0, 0, size, size)
  for (let i = 0; i < 420; i++) {
    const y = (i * 19) % size
    g.fillStyle = i % 2 ? 'rgba(28,16,8,0.28)' : 'rgba(130,96,64,0.16)'
    g.fillRect(0, y, size, 1 + (i % 3))
  }
  // Plank seams & oil stains
  g.strokeStyle = 'rgba(18, 10, 5, 0.78)'
  g.lineWidth = 3
  for (let y = 64; y < size; y += 64) {
    g.beginPath(); g.moveTo(0, y); g.lineTo(size, y); g.stroke()
  }
  g.fillStyle = 'rgba(24, 18, 14, 0.28)'
  g.beginPath(); g.ellipse(size * 0.32, size * 0.42, 36, 20, 0.3, 0, TWO_PI); g.fill()
  g.beginPath(); g.ellipse(size * 0.74, size * 0.72, 26, 16, -0.4, 0, TWO_PI); g.fill()
  const tex = track(new THREE.CanvasTexture(c))
  tex.colorSpace = THREE.SRGBColorSpace
  tex.wrapS = tex.wrapT = THREE.RepeatWrapping
  return tex
}

function createCrtScreenPainter(track, w, h, {variant = 'primary'} = {}) {
  const canvas = makeCanvas(w, h)
  const ctx = canvas ? canvas.getContext('2d') : null
  const texture = canvas ? track(new THREE.CanvasTexture(canvas)) : null
  if (texture) {
    texture.colorSpace = THREE.SRGBColorSpace
    texture.minFilter = THREE.LinearFilter
    texture.magFilter = THREE.LinearFilter
  }

  let cachedState = {
    hauntName: 'MINOTAUR',
    phase: 'PREP',
    nodeId: 'hall',
    kidMode: false,
    allStopped: false,
    hp: 3,
    maxHp: 3,
    sanity: 100,
    maxSanity: 100,
  }
  let cursorOn = true
  let lastSig = ''

  function paint() {
    if (!ctx || !texture) return
    const kid = Boolean(cachedState.kidMode)
    const stopped = Boolean(cachedState.allStopped)
    const fg = variant === 'primary' ? (kid ? '#7dffcf' : '#55ff99') : '#ffbf59'
    const dim = variant === 'primary' ? (kid ? '#2d7a64' : '#1b7a45') : '#7f5516'
    const bg = variant === 'primary' ? '#04120b' : '#120b03'

    ctx.fillStyle = bg
    ctx.fillRect(0, 0, w, h)

    // Subtle phosphor radial glow
    const rad = ctx.createRadialGradient(w * 0.5, h * 0.48, w * 0.08, w * 0.5, h * 0.5, w * 0.65)
    rad.addColorStop(0, variant === 'primary' ? 'rgba(40,180,95,0.20)' : 'rgba(220,145,45,0.18)')
    rad.addColorStop(1, 'rgba(0,0,0,0.52)')
    ctx.fillStyle = rad
    ctx.fillRect(0, 0, w, h)

    if (variant === 'primary') {
      // Top retro OS title bar
      ctx.fillStyle = fg
      ctx.fillRect(18, 16, w - 36, 30)
      ctx.fillStyle = bg
      ctx.font = 'bold 17px monospace'
      ctx.fillText(' TROLL OS v4.9 // HAUNT_DAEMON', 24, 37)

      // Border frame
      ctx.strokeStyle = fg
      ctx.lineWidth = 2
      ctx.strokeRect(18, 16, w - 36, h - 32)

      // Telemetry lines
      ctx.fillStyle = fg
      ctx.font = '16px monospace'
      ctx.fillText(`> HOST   : ${String(cachedState.hauntName || 'UNKNOWN').toUpperCase().slice(0, 18)}`, 32, 74)
      ctx.fillText(`> PHASE  : ${String(cachedState.phase || 'PREP').toUpperCase()}  |  NODE: ${String(cachedState.nodeId || 'hall').toUpperCase()}`, 32, 100)
      ctx.fillText(`> VITALS : HP ${cachedState.hp ?? 3}/${cachedState.maxHp ?? 3}   SAN ${cachedState.sanity ?? 100}/${cachedState.maxSanity ?? 100}`, 32, 126)
      ctx.fillStyle = dim
      ctx.fillText('-------------------------------------------', 32, 148)
      ctx.fillStyle = fg
      ctx.fillText(stopped ? '> CLOCK  : [ALL-STOP LATCHED]' : '> BUS    : /dev/basement0  [OK]', 32, 172)

      // Embedded Troll OS modal dialog box
      const bx = 42, by = 194, bw = w - 84, bh = 112
      ctx.fillStyle = stopped ? '#2a0909' : (kid ? '#0b261e' : '#24140a')
      ctx.fillRect(bx, by, bw, bh)
      ctx.strokeStyle = stopped ? '#ff6b6b' : (kid ? '#7dffcf' : '#ff9d42')
      ctx.lineWidth = 3
      ctx.strokeRect(bx, by, bw, bh)
      ctx.fillStyle = stopped ? '#ff6b6b' : (kid ? '#7dffcf' : '#ff9d42')
      ctx.fillRect(bx, by, bw, 26)
      ctx.fillStyle = '#090909'
      ctx.font = 'bold 14px monospace'
      ctx.fillText(
        stopped ? ' ! SYSTEM HALTED' : (kid ? ' i BASEMENT MONITOR' : ' ! ERR_0x4F: SIGNAL DRIFT'),
        bx + 10, by + 18
      )
      ctx.fillStyle = stopped ? '#ffd4d4' : fg
      ctx.font = '15px monospace'
      ctx.fillText(
        stopped ? 'ALL-STOP ACTIVE. TIMERS FROZEN.' : (kid ? 'All lights & safety floors nominal.' : 'BASEMENT_LINK_UNSTABLE. CHECK NODE.'),
        bx + 16, by + 56
      )
      ctx.fillText(
        stopped ? 'PRESS [F9] TO RESUME.' : (kid ? 'STATUS: BASEMENT_MONITOR_OK' : 'MEM: 0x004F9A  RETRY: ARMED'),
        bx + 16, by + 84
      )

      // Command prompt + blinking block cursor (<= 1.5 Hz)
      ctx.fillStyle = fg
      ctx.font = '16px monospace'
      ctx.fillText(`root@troll-os:~# ${cursorOn ? '\u2588' : ' '}`, 32, h - 34)
    } else {
      // Secondary amber diagnostic oscilloscope + pipe pressure monitor
      ctx.strokeStyle = fg
      ctx.lineWidth = 2
      ctx.strokeRect(12, 12, w - 24, h - 24)
      ctx.fillStyle = fg
      ctx.fillRect(12, 12, w - 24, 24)
      ctx.fillStyle = bg
      ctx.font = 'bold 14px monospace'
      ctx.fillText(' DIAG-02 // PIPE & EMF BUS', 18, 29)

      // Oscilloscope grid
      ctx.strokeStyle = dim
      ctx.lineWidth = 1
      for (let x = 28; x <= w - 28; x += 36) {
        ctx.beginPath(); ctx.moveTo(x, 48); ctx.lineTo(x, 148); ctx.stroke()
      }
      for (let y = 48; y <= 148; y += 25) {
        ctx.beginPath(); ctx.moveTo(28, y); ctx.lineTo(w - 28, y); ctx.stroke()
      }
      // Waveform (static when stopped; gentle discrete phase shift otherwise)
      ctx.strokeStyle = fg
      ctx.lineWidth = 2.5
      ctx.beginPath()
      const phase = cursorOn ? 0.0 : 1.15
      for (let i = 0; i <= 48; i++) {
        const px = 28 + (i / 48) * (w - 56)
        const amp = kid ? 18 : 30
        const py = 98 + Math.sin(i * 0.42 + phase) * amp * Math.cos(i * 0.11)
        if (i === 0) ctx.moveTo(px, py); else ctx.lineTo(px, py)
      }
      ctx.stroke()

      // Bottom status bars
      ctx.fillStyle = fg
      ctx.font = '13px monospace'
      ctx.fillText(`NODE: ${String(cachedState.nodeId || 'hall').toUpperCase()}   STEAM: 42 PSI`, 24, 178)
      ctx.fillText(stopped ? 'STATE: FROZEN [ALL-STOP]' : (kid ? 'MODE : KID SAFE [OK]' : 'ALARM: EMF INTERFERENCE'), 24, 202)
      ctx.fillText(`LINK : ${cursorOn ? 'SYNC [##--]' : 'SYNC [--##]'}`, 24, 226)
    }

    // Fine horizontal CRT scanline texture
    ctx.fillStyle = 'rgba(0, 0, 0, 0.24)'
    for (let y = 0; y < h; y += 3) ctx.fillRect(0, y, w, 1)

    // Bezel corner shadow vignette
    ctx.strokeStyle = 'rgba(0,0,0,0.62)'
    ctx.lineWidth = 10
    ctx.strokeRect(4, 4, w - 8, h - 8)

    texture.needsUpdate = true
  }

  paint()

  return {
    texture,
    syncState(state) {
      if (!state) return
      const next = {
        hauntName: state.hauntName || state.hauntType || cachedState.hauntName,
        phase: state.phase || cachedState.phase,
        nodeId: state.nodeId || cachedState.nodeId,
        kidMode: Boolean(state.kidMode),
        allStopped: Boolean(state.allStopped),
        hp: state.hp ?? cachedState.hp,
        maxHp: state.maxHp ?? cachedState.maxHp,
        sanity: state.sanity ?? cachedState.sanity,
        maxSanity: state.maxSanity ?? cachedState.maxSanity,
      }
      const sig = JSON.stringify(next)
      if (sig === lastSig) return
      lastSig = sig
      cachedState = next
      paint()
    },
    setCursorBlink(on) {
      const b = Boolean(on)
      if (b === cursorOn) return
      cursorOn = b
      paint()
    },
  }
}

class InstanceBatch {
  constructor(geo, mat, parent, track, role) {
    this.geo = geo
    this.mat = mat
    this.parent = parent
    this.track = track
    this.role = role
    this.items = []
    this.mesh = null
  }

  add(x, y, z, sx = 1, sy = 1, sz = 1, rx = 0, ry = 0, rz = 0, color = null) {
    this.items.push({x, y, z, sx, sy, sz, rx, ry, rz, color})
  }

  addLocal(parentMatrix, lx, ly, lz, sx = 1, sy = 1, sz = 1, rx = 0, ry = 0, rz = 0, color = null) {
    const m = new THREE.Matrix4()
    const e = new THREE.Euler(rx, ry, rz, 'XYZ')
    const q = new THREE.Quaternion().setFromEuler(e)
    m.compose(new THREE.Vector3(lx, ly, lz), q, new THREE.Vector3(sx, sy, sz))
    m.premultiply(parentMatrix)
    const p = new THREE.Vector3(), q2 = new THREE.Quaternion(), s2 = new THREE.Vector3()
    m.decompose(p, q2, s2)
    const e2 = new THREE.Euler().setFromQuaternion(q2, 'XYZ')
    this.items.push({x: p.x, y: p.y, z: p.z, sx: s2.x, sy: s2.y, sz: s2.z, rx: e2.x, ry: e2.y, rz: e2.z, color})
  }

  build() {
    if (this.items.length === 0) return null
    const im = this.track(new THREE.InstancedMesh(this.geo, this.mat, this.items.length))
    im.frustumCulled = false
    if (this.role) tagRole(im, this.role)
    const o = new THREE.Object3D()
    let hasColor = false
    for (let i = 0; i < this.items.length; i++) {
      const it = this.items[i]
      o.position.set(it.x, it.y, it.z)
      o.rotation.set(it.rx, it.ry, it.rz)
      o.scale.set(it.sx, it.sy, it.sz)
      o.updateMatrix()
      im.setMatrixAt(i, o.matrix)
      if (it.color) {
        im.setColorAt(i, new THREE.Color(it.color))
        hasColor = true
      }
    }
    im.instanceMatrix.needsUpdate = true
    if (hasColor && im.instanceColor) im.instanceColor.needsUpdate = true
    this.parent.add(im)
    this.mesh = im
    return im
  }
}

function makeWorldMatrix(x, y, z, rx = 0, ry = 0, rz = 0) {
  const m = new THREE.Matrix4()
  m.compose(
    new THREE.Vector3(x, y, z),
    new THREE.Quaternion().setFromEuler(new THREE.Euler(rx, ry, rz, 'XYZ')),
    new THREE.Vector3(1, 1, 1)
  )
  return m
}

export function createBasementGreebles({scene, lean = false, cabinetMeshes = null, exitGroup = null} = {}) {
  const disposables = []
  const track = x => { if (x) disposables.push(x); return x }

  const group = new THREE.Group()
  group.name = 'basement-greebles'
  scene.add(group)

  const attachedToExternal = []
  const lights = []
  let enabled = true
  let animAge = 0
  let lastBlinkStep = 0
  let kidMode = false
  let allStopped = false

  // Shared procedural offline textures
  const rustPlateTex = makeRustedPlateTexture(track, lean ? 128 : 256)
  const stripeTex = makeWarningStripeTexture(track)
  const gaugeTexA = makeGaugeTexture(track, 0.72)
  const gaugeTexB = makeGaugeTexture(track, 0.44)
  const plankTex = makeWoodPlankTexture(track, lean ? 128 : 256)

  const primaryCrt = createCrtScreenPainter(track, 512, 384, {variant: 'primary'})
  const diagCrt = createCrtScreenPainter(track, 384, 256, {variant: 'diag'})

  // Shared materials tagged with greebleRole for Steps 2-16 (MeshPhysicalMaterial for Step 3 anisotropy)
  const metalMats = []
  const mkMetal = (opts, role) => {
    const m = tagRole(track(new THREE.MeshPhysicalMaterial({
      anisotropy: 0.0,
      clearcoat: 0.0,
      clearcoatRoughness: 0.35,
      envMapIntensity: 0.25,
      ...opts,
    })), role)
    metalMats.push(m)
    return m
  }
  const steelMat = mkMetal({color: '#6e7784', roughness: 0.36, metalness: 0.78}, 'metal-pipe')
  const darkIronMat = mkMetal({color: '#8f96a0', roughness: 0.50, metalness: 0.62, map: rustPlateTex}, 'furnace')
  const rustMat = mkMetal({color: '#855336', roughness: 0.72, metalness: 0.42}, 'metal-pipe')
  const brassMat = mkMetal({color: '#b8924e', roughness: 0.30, metalness: 0.88}, 'metal-pipe')
  const copperMat = mkMetal({color: '#a86948', roughness: 0.34, metalness: 0.85}, 'metal-pipe')
  const valveRedMat = mkMetal({color: '#a83028', roughness: 0.44, metalness: 0.48}, 'metal-pipe')
  const crtBeigeMat = tagRole(track(new THREE.MeshStandardMaterial({
    color: '#7c7668', roughness: 0.74, metalness: 0.06,
  })), 'crt-housing')
  const crtDarkMat = tagRole(track(new THREE.MeshStandardMaterial({
    color: '#2d3138', roughness: 0.60, metalness: 0.25,
  })), 'crt-housing')
  const cableBlackMat = tagRole(track(new THREE.MeshStandardMaterial({
    color: '#1b1d22', roughness: 0.72, metalness: 0.12,
  })), 'crt-housing')
  const cableAmberMat = tagRole(track(new THREE.MeshStandardMaterial({
    color: '#825224', roughness: 0.65, metalness: 0.08,
  })), 'crt-housing')
  const cableBlueMat = tagRole(track(new THREE.MeshStandardMaterial({
    color: '#294869', roughness: 0.65, metalness: 0.10,
  })), 'crt-housing')
  const woodMat = tagRole(track(new THREE.MeshStandardMaterial({
    color: '#7a5d42', roughness: 0.88, metalness: 0.04, map: plankTex,
  })), 'wood-frame')
  const stripeMat = tagRole(track(new THREE.MeshStandardMaterial({
    color: '#ffffff', roughness: 0.62, metalness: 0.12, map: stripeTex,
  })), 'metal-cabinet')
  const gaugeMatA = tagRole(track(new THREE.MeshStandardMaterial({
    color: '#ffffff', roughness: 0.25, metalness: 0.15, map: gaugeTexA,
    emissive: '#352f24', emissiveIntensity: 0.25,
  })), 'glass')
  const gaugeMatB = tagRole(track(new THREE.MeshStandardMaterial({
    color: '#ffffff', roughness: 0.25, metalness: 0.15, map: gaugeTexB,
    emissive: '#2c2b24', emissiveIntensity: 0.25,
  })), 'glass')
  const ledBaseMat = tagRole(track(new THREE.MeshBasicMaterial({color: '#ffffff'})), 'lamp-fixture')
  const bulbGlassMat = tagRole(track(new THREE.MeshStandardMaterial({
    color: '#fff4cf', emissive: '#ffcf7a', emissiveIntensity: 2.0, roughness: 0.18,
  })), 'lamp-fixture')
  const bulkheadGlassMat = tagRole(track(new THREE.MeshStandardMaterial({
    color: '#ffe6c2', emissive: '#ffa654', emissiveIntensity: 1.5, roughness: 0.28,
  })), 'lamp-fixture')
  const exitGlassMat = tagRole(track(new THREE.MeshStandardMaterial({
    color: '#c9ffe0', emissive: '#4dff9a', emissiveIntensity: 1.4, roughness: 0.28,
  })), 'lamp-fixture')
  const emberMat = tagRole(track(new THREE.MeshStandardMaterial({
    color: '#ff5c14', emissive: '#ff3800', emissiveIntensity: 1.35, roughness: 0.5,
  })), 'furnace')
  const primaryScreenMat = tagRole(track(new THREE.MeshStandardMaterial({
    map: primaryCrt.texture,
    emissiveMap: primaryCrt.texture,
    emissive: '#a8ffc8',
    emissiveIntensity: 1.15,
    color: '#b8ffd6',
    roughness: 0.68,
    metalness: 0.0,
  })), 'crt-screen')
  const diagScreenMat = tagRole(track(new THREE.MeshStandardMaterial({
    map: diagCrt.texture,
    emissiveMap: diagCrt.texture,
    emissive: '#ffd58a',
    emissiveIntensity: 1.05,
    color: '#ffe4b0',
    roughness: 0.68,
    metalness: 0.0,
  })), 'crt-screen')

  // Shared geometries
  const boxGeo = track(new THREE.BoxGeometry(1, 1, 1))
  const hexBoltGeo = track(new THREE.CylinderGeometry(0.014, 0.014, 0.016, 6))
  const cylSmallGeo = track(new THREE.CylinderGeometry(1, 1, 1, lean ? 6 : 10))
  const pipeGeo = track(new THREE.CylinderGeometry(1, 1, 1, lean ? 8 : 14))
  const flangeGeo = track(new THREE.CylinderGeometry(1, 1, 1, lean ? 10 : 16))
  const handwheelGeo = track(new THREE.TorusGeometry(0.11, 0.016, lean ? 6 : 8, lean ? 12 : 18))
  const bulbGeo = track(new THREE.SphereGeometry(0.095, 10, 8))
  const unitSphereGeo = track(new THREE.SphereGeometry(1, 10, 8))
  const wireRingGeo = track(new THREE.TorusGeometry(1, 0.06, 5, lean ? 10 : 14))

  const worldMatrixOf = obj => {
    obj.updateMatrixWorld(true)
    return obj.matrixWorld.clone()
  }

  const addPipeRun = (parent, x0, y0, z0, x1, y1, z1, radius, mat, {flangeCount = 2, role = 'metal-pipe'} = {}) => {
    const a = new THREE.Vector3(x0, y0, z0)
    const b = new THREE.Vector3(x1, y1, z1)
    const dir = b.clone().sub(a)
    const len = dir.length()
    if (len < 0.01) return
    const mid = a.clone().add(b).multiplyScalar(0.5)
    const q = new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0, 1, 0), dir.clone().normalize())
    const m = new THREE.Mesh(pipeGeo, mat)
    m.position.copy(mid)
    m.quaternion.copy(q)
    m.scale.set(radius, len, radius)
    m.receiveShadow = true
    tagRole(m, role)
    parent.add(m)

    // Bolted flanges along run (fastener positions transformed into world space)
    const parentWM = worldMatrixOf(parent)
    const tangent = Math.abs(dir.y / len) > 0.9 ? new THREE.Vector3(1, 0, 0) : new THREE.Vector3(0, 1, 0)
    tangent.cross(dir).normalize()
    const bitangent = dir.clone().normalize().cross(tangent).normalize()
    const boltRing = lean ? 4 : 6
    for (let f = 0; f < flangeCount; f++) {
      const t = (f + 0.5) / flangeCount
      const fp = a.clone().lerp(b, t)
      const fl = new THREE.Mesh(flangeGeo, rustMat)
      fl.position.copy(fp)
      fl.quaternion.copy(q)
      fl.scale.set(radius * 1.55, 0.036, radius * 1.55)
      tagRole(fl, role)
      parent.add(fl)
      for (let bi = 0; bi < boltRing; bi++) {
        const ang = (bi / boltRing) * TWO_PI
        const bp = fp.clone()
          .addScaledVector(tangent, Math.cos(ang) * radius * 1.3)
          .addScaledVector(bitangent, Math.sin(ang) * radius * 1.3)
        boltBatch.addLocal(parentWM, bp.x, bp.y, bp.z, 0.72, 1.8, 0.72,
          Math.abs(dir.z / len) > 0.7 ? Math.PI * 0.5 : 0,
          0,
          Math.abs(dir.x / len) > 0.7 ? Math.PI * 0.5 : 0
        )
      }
    }
  }

  const addHandwheelValve = (parent, x, y, z, rx = 0, ry = 0, rz = 0) => {
    const vg = new THREE.Group()
    vg.position.set(x, y, z)
    vg.rotation.set(rx, ry, rz)
    addCyl(vg, flangeGeo, brassMat, 0.065, 0.14, 0, 0, 0, 0, 0, Math.PI * 0.5, 'metal-pipe')
    addCyl(vg, cylSmallGeo, steelMat, 0.018, 0.14, 0, 0.09, 0, 0, 0, 0, 'metal-pipe')
    const wheel = new THREE.Mesh(handwheelGeo, valveRedMat)
    wheel.rotation.x = Math.PI * 0.5
    wheel.position.y = 0.16
    tagRole(wheel, 'metal-pipe')
    vg.add(wheel)
    for (let s = 0; s < 3; s++) {
      addBox(vg, valveRedMat, 0.20, 0.016, 0.016, 0, 0.16, 0, 0, (s * Math.PI) / 3, 0, 'metal-pipe')
    }
    brassFittingBatch.addLocal(worldMatrixOf(parent), x, y + 0.03, z, 2.2, 2.0, 2.2, rx, ry, rz)
    parent.add(vg)
  }

  // Shared InstancedMesh fastener & detail batches
  const boltBatch = new InstanceBatch(hexBoltGeo, steelMat, group, track, 'metal-pipe')
  const rustBracketBatch = new InstanceBatch(boxGeo, rustMat, group, track, 'metal-pipe')
  const louverBatch = new InstanceBatch(boxGeo, crtDarkMat, group, track, 'crt-housing')
  const brassFittingBatch = new InstanceBatch(hexBoltGeo, brassMat, group, track, 'metal-pipe')
  const keycapBatch = new InstanceBatch(boxGeo, crtBeigeMat, group, track, 'crt-housing')
  const ledBatch = new InstanceBatch(boxGeo, ledBaseMat, group, track, 'lamp-fixture')

  const addBox = (parent, mat, w, h, d, x, y, z, rx = 0, ry = 0, rz = 0, role = null, shadow = false) => {
    const m = new THREE.Mesh(boxGeo, mat)
    m.scale.set(w, h, d)
    m.position.set(x, y, z)
    if (rx || ry || rz) m.rotation.set(rx, ry, rz)
    m.castShadow = !lean && shadow
    m.receiveShadow = true
    if (role) tagRole(m, role)
    parent.add(m)
    return m
  }

  const addCyl = (parent, geo, mat, r, len, x, y, z, rx = 0, ry = 0, rz = 0, role = null) => {
    const m = new THREE.Mesh(geo, mat)
    m.scale.set(r, len, r)
    m.position.set(x, y, z)
    if (rx || ry || rz) m.rotation.set(rx, ry, rz)
    m.receiveShadow = true
    if (role) tagRole(m, role)
    parent.add(m)
    return m
  }

  const addCable = (parent, points, radius, mat, segs = null, role = 'crt-housing') => {
    const curve = new THREE.CatmullRomCurve3(points.map(p => new THREE.Vector3(p[0], p[1], p[2])))
    const geo = track(new THREE.TubeGeometry(curve, segs ?? (lean ? 12 : 22), radius, lean ? 5 : 7, false))
    const m = new THREE.Mesh(geo, mat)
    if (role) tagRole(m, role)
    parent.add(m)
    return m
  }

  const addPressureGauge = (parent, x, y, z, ry = 0, alt = false) => {
    const gg = new THREE.Group()
    gg.position.set(x, y, z)
    gg.rotation.y = ry
    addCyl(gg, cylSmallGeo, brassMat, 0.014, 0.10, 0, -0.07, 0, 0, 0, 0, 'metal-pipe')
    addCyl(gg, flangeGeo, darkIronMat, 0.095, 0.05, 0, 0.02, 0, Math.PI * 0.5, 0, 0, 'metal-pipe')
    addCyl(gg, flangeGeo, brassMat, 0.099, 0.014, 0, 0.02, 0.024, Math.PI * 0.5, 0, 0, 'metal-pipe')
    const face = new THREE.Mesh(track(new THREE.CircleGeometry(0.082, 18)), alt ? gaugeMatB : gaugeMatA)
    face.position.set(0, 0.02, 0.033)
    tagRole(face, 'glass')
    gg.add(face)
    parent.add(gg)
  }

  const addRustedPortCluster = (parent, parentMatrix, lx, ly, lz, ry = 0) => {
    const m = new THREE.Matrix4().compose(
      new THREE.Vector3(lx, ly, lz),
      new THREE.Quaternion().setFromEuler(new THREE.Euler(0, ry, 0)),
      new THREE.Vector3(1, 1, 1)
    )
    const wm = parentMatrix.clone().multiply(m)
    rustBracketBatch.addLocal(wm, 0, 0, 0, 0.28, 0.14, 0.018)
    brassFittingBatch.addLocal(wm, -0.06, 0.03, 0.016, 4.2, 1.5, 1.6, Math.PI * 0.5, 0, 0)
    brassFittingBatch.addLocal(wm, 0.06, 0.03, 0.016, 2.8, 1.5, 1.4, Math.PI * 0.5, 0, 0)
    for (let i = 0; i < 3; i++) {
      brassFittingBatch.addLocal(wm, -0.08 + i * 0.045, -0.035, 0.018, 0.9, 1.7, 0.9, Math.PI * 0.5, 0, 0)
    }
    louverBatch.addLocal(wm, 0.075, -0.035, 0.014, 0.065, 0.045, 0.022)
    for (const sx of [-0.125, 0.125]) for (const sy of [-0.055, 0.055]) {
      boltBatch.addLocal(wm, sx, sy, 0.014, 0.55, 1.0, 0.55, Math.PI * 0.5, 0, 0)
    }
  }

  const addCrtMonitor = (parent, x, y, z, ry, screenMat, scale = 1.0) => {
    const crt = new THREE.Group()
    crt.position.set(x, y, z)
    crt.rotation.y = ry
    crt.scale.setScalar(scale)
    parent.add(crt)
    const wm = worldMatrixOf(crt)

    // Tilt-swivel pedestal base & neck
    addBox(crt, crtDarkMat, 0.36, 0.04, 0.34, 0, 0.02, -0.04, 0, 0, 0, 'crt-housing', true)
    addCyl(crt, flangeGeo, crtDarkMat, 0.11, 0.07, 0, 0.065, -0.04, 0, 0, 0, 'crt-housing')
    for (const sx of [-0.15, 0.15]) for (const sz of [-0.18, 0.10]) {
      boltBatch.addLocal(wm, sx, 0.045, sz, 0.65, 0.9, 0.65)
    }

    // Main retro housing + thick beveled bezel + tapered cathode rear cowl
    addBox(crt, crtBeigeMat, 0.58, 0.48, 0.34, 0, 0.33, -0.02, 0, 0, 0, 'crt-housing', true)
    // Top, bottom, left, right bezel frame proud of recessed screen glass
    addBox(crt, crtBeigeMat, 0.60, 0.055, 0.07, 0, 0.55, 0.17, 0, 0, 0, 'crt-housing')
    addBox(crt, crtBeigeMat, 0.60, 0.085, 0.07, 0, 0.125, 0.17, 0, 0, 0, 'crt-housing')
    addBox(crt, crtBeigeMat, 0.055, 0.48, 0.07, -0.272, 0.33, 0.17, 0, 0, 0, 'crt-housing')
    addBox(crt, crtBeigeMat, 0.055, 0.48, 0.07, 0.272, 0.33, 0.17, 0, 0, 0, 'crt-housing')
    // Tapered rear CRT neck enclosure
    addBox(crt, crtBeigeMat, 0.44, 0.36, 0.18, 0, 0.33, -0.26, 0, 0, 0, 'crt-housing', true)
    addBox(crt, crtDarkMat, 0.28, 0.22, 0.10, 0, 0.33, -0.39, 0, 0, 0, 'crt-housing')

    // Live Troll OS CRT screen plane (proud of bezel backing to avoid z-fighting)
    const screen = new THREE.Mesh(track(new THREE.PlaneGeometry(0.49, 0.365)), screenMat)
    screen.position.set(0, 0.345, 0.158)
    tagRole(screen, 'crt-screen')
    crt.add(screen)

    // Front rotary brightness/contrast knobs, recessed power switch, green status LED
    for (let i = 0; i < 3; i++) {
      addCyl(crt, cylSmallGeo, crtDarkMat, 0.015, 0.025, 0.08 + i * 0.045, 0.12, 0.205, Math.PI * 0.5, 0, 0, 'crt-housing')
    }
    addBox(crt, crtDarkMat, 0.036, 0.024, 0.02, 0.225, 0.12, 0.205, 0, 0, 0, 'crt-housing')
    ledBatch.addLocal(wm, -0.21, 0.12, 0.207, 0.022, 0.014, 0.010, 0, 0, 0, '#55ff99')
    // Side & top instanced cooling louver vents
    const louverRows = lean ? 5 : 9
    for (let i = 0; i < louverRows; i++) {
      const lx = -0.20 + (i / Math.max(1, louverRows - 1)) * 0.40
      louverBatch.addLocal(wm, lx, 0.573, -0.05, 0.022, 0.014, 0.22)
      louverBatch.addLocal(wm, -0.293, 0.20 + (i / louverRows) * 0.28, -0.06, 0.014, 0.012, 0.20)
      louverBatch.addLocal(wm, 0.293, 0.20 + (i / louverRows) * 0.28, -0.06, 0.014, 0.012, 0.20)
    }
    // Corner housing screws
    for (const sx of [-0.265, 0.265]) for (const sy of [0.115, 0.545]) {
      boltBatch.addLocal(wm, sx, sy, 0.208, 0.5, 0.8, 0.5, Math.PI * 0.5, 0, 0)
    }
    // Rear rusted port cluster
    addRustedPortCluster(crt, wm, 0, 0.26, -0.445, Math.PI)
    return crt
  }

  // ------------------------------------------------------------------
  // 1. Primary Workbench + Troll OS CRT Terminal Station at (6.2, 0, 2.4)
  // ------------------------------------------------------------------
  const bench = new THREE.Group()
  bench.name = 'workbench-crt-station'
  bench.position.set(6.2, 0, 2.4)
  group.add(bench)
  const benchWM = makeWorldMatrix(6.2, 0, 2.4)

  // Heavy L-angle steel legs, cross rails, tabletop, lower shelf
  const legX = [-1.10, 1.10], legZ = [-0.38, 0.38]
  for (const lx of legX) for (const lz of legZ) {
    addBox(bench, darkIronMat, 0.08, 0.86, 0.08, lx, 0.43, lz, 0, 0, 0, 'metal-cabinet', true)
    addBox(bench, rustMat, 0.14, 0.025, 0.14, lx, 0.0125, lz, 0, 0, 0, 'metal-cabinet')
    for (const bx of [-0.045, 0.045]) {
      boltBatch.addLocal(benchWM, lx + bx, 0.03, lz, 0.75, 1.0, 0.75)
    }
    // Corner gusset bracket
    rustBracketBatch.addLocal(benchWM, lx * 0.90, 0.78, lz, 0.14, 0.12, 0.035)
    boltBatch.addLocal(benchWM, lx * 0.88, 0.78, lz + (lz > 0 ? 0.024 : -0.024), 0.7, 1.0, 0.7, Math.PI * 0.5, 0, 0)
  }
  addBox(bench, steelMat, 2.26, 0.05, 0.06, 0, 0.24, -0.38, 0, 0, 0, 'metal-cabinet')
  addBox(bench, steelMat, 2.26, 0.05, 0.06, 0, 0.24, 0.38, 0, 0, 0, 'metal-cabinet')
  addBox(bench, steelMat, 0.06, 0.05, 0.82, -1.10, 0.24, 0, 0, 0, 0, 'metal-cabinet')
  addBox(bench, steelMat, 0.06, 0.05, 0.82, 1.10, 0.24, 0, 0, 0, 0, 'metal-cabinet')
  addBox(bench, woodMat, 2.40, 0.075, 0.94, 0, 0.88, 0, 0, 0, 0, 'wood-frame', true)
  addBox(bench, steelMat, 2.42, 0.08, 0.022, 0, 0.88, -0.47, 0, 0, 0, 'metal-cabinet')
  addBox(bench, steelMat, 2.42, 0.08, 0.022, 0, 0.88, 0.47, 0, 0, 0, 'metal-cabinet')
  addBox(bench, woodMat, 2.20, 0.04, 0.78, 0, 0.27, 0, 0, 0, 0, 'wood-frame')

  // Spare rusted chassis & coiled cable reel on lower shelf
  addBox(bench, darkIronMat, 0.62, 0.22, 0.44, -0.62, 0.40, 0.02, 0, 0.14, 0, 'crt-housing', true)
  addCyl(bench, flangeGeo, rustMat, 0.22, 0.03, 0.56, 0.31, 0.02, 0, 0, 0, 'metal-pipe')
  addCyl(bench, flangeGeo, cableBlackMat, 0.16, 0.18, 0.56, 0.40, 0.02, 0, 0, 0, 'crt-housing')
  addCyl(bench, flangeGeo, rustMat, 0.22, 0.03, 0.56, 0.50, 0.02, 0, 0, 0, 'metal-pipe')

  // Cast-iron bench vise on far south-east corner (clear of keyboard & CRT silhouette)
  addBox(bench, darkIronMat, 0.20, 0.14, 0.18, 0.96, 0.98, 0.28, 0, -0.25, 0, 'metal-cabinet')
  addBox(bench, steelMat, 0.16, 0.10, 0.04, 0.98, 1.04, 0.37, 0, -0.25, 0, 'metal-cabinet')
  addCyl(bench, cylSmallGeo, steelMat, 0.015, 0.22, 1.00, 1.00, 0.42, 0, -0.25, Math.PI * 0.5, 'metal-cabinet')

  // Classic stacked workstation: Desktop Terminal Unit under CRT Monitor, angled WNW toward spawn & spine
  const crtYaw = -2.02
  const stX = 0.08, stZ = -0.02
  const fwdX = Math.sin(crtYaw), fwdZ = Math.cos(crtYaw) // (~ -0.901, -0.434)

  // Desktop Terminal Unit / Tape Drive Chassis beneath CRT
  const pcGroup = new THREE.Group()
  pcGroup.position.set(stX, 0.918, stZ)
  pcGroup.rotation.y = crtYaw
  bench.add(pcGroup)
  const pcWM = benchWM.clone().multiply(makeWorldMatrix(stX, 0.918, stZ, 0, crtYaw, 0))
  addBox(pcGroup, darkIronMat, 0.62, 0.22, 0.52, 0, 0.11, 0, 0, 0, 0, 'crt-housing', true)
  addBox(pcGroup, crtBeigeMat, 0.64, 0.20, 0.04, 0, 0.11, 0.26, 0, 0, 0, 'crt-housing')
  // Dual 5.25" floppy / magnetic tape bays
  addBox(pcGroup, crtDarkMat, 0.24, 0.055, 0.02, -0.14, 0.15, 0.285, 0, 0, 0, 'crt-housing')
  addBox(pcGroup, crtDarkMat, 0.24, 0.055, 0.02, -0.14, 0.075, 0.285, 0, 0, 0, 'crt-housing')
  addBox(pcGroup, cableBlackMat, 0.20, 0.010, 0.01, -0.14, 0.152, 0.298, 0, 0, 0, 'crt-housing')
  addBox(pcGroup, cableBlackMat, 0.20, 0.010, 0.01, -0.14, 0.077, 0.298, 0, 0, 0, 'crt-housing')
  // Key-lock cylinder & LEDs + intake vents
  brassFittingBatch.addLocal(pcWM, 0.18, 0.14, 0.288, 1.1, 1.2, 1.1, Math.PI * 0.5, 0, 0)
  ledBatch.addLocal(pcWM, 0.10, 0.08, 0.288, 0.022, 0.014, 0.010, 0, 0, 0, '#55ff99')
  ledBatch.addLocal(pcWM, 0.15, 0.08, 0.288, 0.022, 0.014, 0.010, 0, 0, 0, '#ffaa33')
  for (let i = 0; i < (lean ? 4 : 7); i++) {
    louverBatch.addLocal(pcWM, -0.314, 0.05 + i * 0.020, 0.0, 0.014, 0.010, 0.34)
    louverBatch.addLocal(pcWM, 0.314, 0.05 + i * 0.020, 0.0, 0.014, 0.010, 0.34)
  }
  const fanRing = new THREE.Mesh(wireRingGeo, steelMat)
  fanRing.position.set(0.14, 0.12, -0.268)
  fanRing.scale.setScalar(0.068)
  pcGroup.add(fanRing)
  addRustedPortCluster(pcGroup, pcWM, -0.10, 0.11, -0.268, Math.PI)

  // Primary CRT Monitor seated cleanly atop the desktop PC housing
  addCrtMonitor(bench, stX, 1.138, stZ, crtYaw, primaryScreenMat, 1.10)

  // Angled Mechanical Keyboard centered 0.44m in front of the desktop unit (zero overlap!)
  const kbX = stX + fwdX * 0.46
  const kbZ = stZ + fwdZ * 0.46
  const kb = new THREE.Group()
  kb.position.set(kbX, 0.918, kbZ)
  kb.rotation.y = crtYaw
  bench.add(kb)
  const kbWM = benchWM.clone().multiply(makeWorldMatrix(kbX, 0.918, kbZ, 0, crtYaw, 0))
  addBox(kb, crtDarkMat, 0.48, 0.036, 0.18, 0, 0.018, 0, 0.09, 0, 0, 'crt-housing')
  const keyCols = lean ? 8 : 13
  for (let r = 0; r < 4; r++) {
    for (let c = 0; c < keyCols; c++) {
      const kx = -0.20 + (c / Math.max(1, keyCols - 1)) * 0.40
      const kz = -0.052 + r * 0.034
      keycapBatch.addLocal(kbWM, kx, 0.042 + (3 - r) * 0.003, kz, 0.022, 0.014, 0.024)
    }
  }
  keycapBatch.addLocal(kbWM, -0.02, 0.042, 0.072, 0.15, 0.014, 0.024)

  // Bolted power strip + draped multi-gauge cables to East wall conduit box
  addBox(bench, crtDarkMat, 0.44, 0.05, 0.09, 0.72, 0.94, 0.02, 0, Math.PI * 0.5, 0, 'crt-housing')
  ledBatch.addLocal(benchWM, 0.72, 0.97, 0.19, 0.014, 0.012, 0.022, 0, 0, 0, '#ff4d4d')
  addCable(bench, [[stX - fwdX * 0.34, 1.32, stZ - fwdZ * 0.34], [0.56, 1.12, -0.22], [0.72, 0.96, -0.10]], 0.013, cableBlackMat)
  addCable(bench, [[stX - fwdX * 0.28, 1.04, stZ - fwdZ * 0.28], [0.68, 0.98, 0.22], [1.18, 0.86, 0.15], [1.56, 1.46, 0.08]], 0.016, cableAmberMat)
  addCable(bench, [[kbX - fwdX * 0.09, 0.94, kbZ - fwdZ * 0.09], [kbX + 0.14, 0.96, kbZ + 0.12], [stX + fwdX * 0.28, 1.02, stZ + fwdZ * 0.28]], 0.011, cableBlackMat)
  addCable(bench, [[0.34, 1.04, 0.12], [0.95, 0.84, 0.24], [1.40, 0.65, 0.16], [1.56, 1.60, 0.10]], 0.015, cableBlueMat)
  addCable(bench, [[0.72, 0.94, 0.22], [1.05, 0.52, 0.38], [1.48, 0.32, 0.24], [1.56, 1.48, 0.22]], 0.014, cableBlackMat)
  // East wall conduit junction box feeding the workbench
  addBox(group, darkIronMat, 0.16, 0.30, 0.28, 7.90, 1.56, 2.48, 0, 0, 0, 'metal-cabinet')
  boltBatch.add(7.815, 1.67, 2.38, 0.6, 0.9, 0.6, 0, 0, Math.PI * 0.5)
  boltBatch.add(7.815, 1.45, 2.58, 0.6, 0.9, 0.6, 0, 0, Math.PI * 0.5)

  // Local CRT phosphor spill light illuminating keyboard & cables
  const crtLight = new THREE.PointLight('#55ff99', 1.25, 4.6, 1.6)
  crtLight.position.set(5.45, 1.38, 2.15)
  group.add(crtLight)
  lights.push({light: crtLight, adult: 1.25, kid: 0.9})

  // ------------------------------------------------------------------
  // 2. North-Center Diagnostic Terminal Rack at (1.95, 0, -6.35) (clear of N doorway!)
  // ------------------------------------------------------------------
  const diag = new THREE.Group()
  diag.name = 'north-terminal-console'
  diag.position.set(1.95, 0, -6.35)
  group.add(diag)
  const diagWM = makeWorldMatrix(1.95, 0, -6.35)
  addBox(diag, darkIronMat, 1.42, 0.96, 0.62, 0, 0.48, 0, 0, 0, 0, 'metal-cabinet', true)
  addBox(diag, steelMat, 1.48, 0.06, 0.68, 0, 0.98, 0.02, 0, 0, 0, 'metal-cabinet')
  // Lower rack rails & bolted mounting ears
  for (let i = 0; i < 4; i++) {
    addBox(diag, crtDarkMat, 1.24, 0.16, 0.04, 0, 0.22 + i * 0.20, 0.31, 0, 0, 0, 'crt-housing')
    for (const sx of [-0.66, 0.66]) {
      boltBatch.addLocal(diagWM, sx, 0.22 + i * 0.20, 0.335, 0.7, 0.9, 0.7, Math.PI * 0.5, 0, 0)
    }
    if (i < 3) ledBatch.addLocal(diagWM, -0.52 + i * 0.08, 0.82, 0.338, 0.022, 0.014, 0.010, 0, 0, 0, i === 0 ? '#55ff99' : '#ffaa33')
  }
  // Secondary amber CRT unit on top facing South (+Z)
  addCrtMonitor(diag, -0.26, 1.01, -0.02, 0.05, diagScreenMat, 0.98)
  // Vertical patch bay + draped patch cords
  addBox(diag, darkIronMat, 0.48, 0.66, 0.24, 0.42, 1.34, -0.14, 0, 0, 0, 'metal-cabinet', true)
  for (let r = 0; r < 3; r++) for (let c = 0; c < 4; c++) {
    brassFittingBatch.addLocal(diagWM, 0.27 + c * 0.095, 1.18 + r * 0.13, -0.015, 0.85, 1.5, 0.85, Math.PI * 0.5, 0, 0)
  }
  addCable(diag, [[0.27, 1.44, -0.01], [0.35, 1.32, 0.14], [0.555, 1.18, -0.01]], 0.011, cableAmberMat, 14)
  addCable(diag, [[0.365, 1.31, -0.01], [0.22, 1.16, 0.16], [0.06, 1.18, -0.16]], 0.012, cableBlueMat, 14)
  addCable(diag, [[0.555, 1.44, -0.01], [0.68, 1.55, 0.06], [0.76, 1.85, -0.18]], 0.014, cableBlackMat, 14)
  addRustedPortCluster(diag, diagWM, 0.665, 1.34, -0.14, Math.PI * 0.5)

  const diagLight = new THREE.PointLight('#ffbf59', 1.8, 5.2, 1.5)
  diagLight.position.set(1.75, 1.45, -5.65)
  group.add(diagLight)
  lights.push({light: diagLight, adult: 1.8, kid: 1.1})

  // ------------------------------------------------------------------
  // 3. Riveted Cast-Iron Furnace & Flue Assembly at (6.4, 0, -5.6)
  // ------------------------------------------------------------------
  const furnace = new THREE.Group()
  furnace.name = 'furnace-assembly'
  furnace.position.set(6.4, 0, -5.6)
  group.add(furnace)
  const furnWM = makeWorldMatrix(6.4, 0, -5.6)
  addBox(furnace, darkIronMat, 1.42, 2.02, 1.42, 0, 1.01, 0, 0, 0, 0, 'furnace', true)
  // Heavy corner angle straps & base plinth
  addBox(furnace, rustMat, 1.52, 0.12, 1.52, 0, 0.06, 0, 0, 0, 0, 'furnace')
  addBox(furnace, rustMat, 1.50, 0.10, 1.50, 0, 2.01, 0, 0, 0, 0, 'furnace')
  for (const sx of [-0.71, 0.71]) for (const sz of [-0.71, 0.71]) {
    addBox(furnace, steelMat, 0.09, 2.02, 0.09, sx, 1.01, sz, 0, 0, 0, 'furnace')
    for (let r = 0; r < (lean ? 4 : 7); r++) {
      const ry = 0.24 + r * 0.27
      boltBatch.addLocal(furnWM, sx, ry, sz + (sz > 0 ? 0.048 : -0.048), 0.72, 1.0, 0.72, Math.PI * 0.5, 0, 0)
      boltBatch.addLocal(furnWM, sx + (sx > 0 ? 0.048 : -0.048), ry, sz, 0.72, 1.0, 0.72, 0, 0, Math.PI * 0.5)
    }
  }
  // Hinged firebox door facing South (+Z) with dark cast-iron grate bars over ember slit
  addBox(furnace, rustMat, 0.74, 0.62, 0.09, 0, 0.72, 0.74, 0, 0, 0, 'furnace')
  addBox(furnace, emberMat, 0.48, 0.24, 0.02, 0, 0.74, 0.79, 0, 0, 0, 'furnace')
  for (let i = 0; i < 7; i++) {
    louverBatch.addLocal(furnWM, -0.24 + i * 0.080, 0.74, 0.805, 0.036, 0.28, 0.025)
  }
  addBox(furnace, crtDarkMat, 0.54, 0.035, 0.03, 0, 0.74, 0.805, 0, 0, 0, 'furnace')
  // Side access door facing West (-X)
  addBox(furnace, steelMat, 0.08, 0.58, 0.68, -0.74, 1.38, 0, 0, 0, 0, 'furnace')
  addBox(furnace, emberMat, 0.02, 0.055, 0.42, -0.785, 1.38, 0, 0, 0, 0, 'furnace')
  for (let i = 0; i < 5; i++) {
    louverBatch.addLocal(furnWM, -0.795, 1.38, -0.18 + i * 0.09, 0.022, 0.14, 0.028)
  }
  // Flue duct rising to ceiling with bolted collar rings & damper lever
  addPipeRun(furnace, 0, 2.02, 0, 0, 3.45, 0, 0.19, steelMat, {flangeCount: 2, role: 'furnace'})
  addCyl(furnace, cylSmallGeo, valveRedMat, 0.020, 0.34, -0.24, 2.52, 0.10, 0, 0, Math.PI * 0.35, 'furnace')
  // Steam manifold pipe, 90-deg bottom return elbow into furnace, handwheel valve & pressure gauge
  addPipeRun(furnace, -0.76, 0.55, 0.42, -0.76, 2.95, 0.42, 0.055, copperMat, {flangeCount: 2})
  addPipeRun(furnace, -0.76, 0.55, 0.42, -0.52, 0.55, 0.42, 0.055, copperMat, {flangeCount: 1})
  const elbow = new THREE.Mesh(unitSphereGeo, copperMat)
  elbow.position.set(-0.76, 0.55, 0.42)
  elbow.scale.setScalar(0.068)
  tagRole(elbow, 'metal-pipe')
  furnace.add(elbow)
  addHandwheelValve(furnace, -0.76, 1.15, 0.42, 0, 0, Math.PI * 0.5)
  addPressureGauge(furnace, -0.76, 1.66, 0.52, -Math.PI * 0.4, false)

  const furnaceGlow = new THREE.PointLight('#ff6a22', 1.4, 4.4, 1.6)
  furnaceGlow.position.set(5.35, 1.1, -4.75)
  group.add(furnaceGlow)
  lights.push({light: furnaceGlow, adult: 1.4, kid: 0.4})

  // ------------------------------------------------------------------
  // 4. Slotted-Angle Storage Rack (-7.4, 0, 1.8) & South Shelf (0, 0, 6.5)
  // ------------------------------------------------------------------
  const buildRack = (rx, rz, w, d, h, levels) => {
    const rg = new THREE.Group()
    rg.position.set(rx, 0, rz)
    group.add(rg)
    const rWM = makeWorldMatrix(rx, 0, rz)
    for (const sx of [-w * 0.5 + 0.03, w * 0.5 - 0.03]) for (const sz of [-d * 0.5 + 0.03, d * 0.5 - 0.03]) {
      addBox(rg, darkIronMat, 0.055, h, 0.055, sx, h * 0.5, sz, 0, 0, 0, 'metal-cabinet', true)
      rustBracketBatch.addLocal(rWM, sx, 0.015, sz, 0.11, 0.03, 0.11)
    }
    for (let i = 0; i < levels; i++) {
      const ly = 0.28 + i * ((h - 0.44) / Math.max(1, levels - 1))
      addBox(rg, woodMat, w - 0.04, 0.045, d - 0.04, 0, ly, 0, 0, 0, 0, 'wood-frame', true)
      addBox(rg, steelMat, w, 0.04, 0.025, 0, ly - 0.025, d * 0.5 - 0.015, 0, 0, 0, 'metal-cabinet')
      addBox(rg, steelMat, w, 0.04, 0.025, 0, ly - 0.025, -d * 0.5 + 0.015, 0, 0, 0, 'metal-cabinet')
      // Corner bolt heads
      for (const sx of [-w * 0.46, w * 0.46]) for (const sz of [-d * 0.46, d * 0.46]) {
        boltBatch.addLocal(rWM, sx, ly, sz, 0.55, 1.0, 0.55)
      }
    }
    // Cross-brace bars on back edge
    addBox(rg, rustMat, 0.025, h * 0.9, 0.025, w * 0.45, h * 0.5, 0, 0.42, 0, 0, 'metal-cabinet')
    // Equipment crates, spare monitor chassis & toolboxes
    addBox(rg, darkIronMat, Math.min(0.46, w * 0.72), 0.34, 0.48, 0, 0.47, -d * 0.28, 0, 0.08, 0, 'crt-housing', true)
    addBox(rg, rustMat, Math.min(0.42, w * 0.68), 0.28, 0.42, 0, 0.86, d * 0.20, 0, -0.06, 0, 'metal-cabinet', true)
    addBox(rg, crtBeigeMat, Math.min(0.40, w * 0.62), 0.32, 0.38, 0, 1.46, -d * 0.14, 0, 0.12, 0, 'crt-housing', true)
    addCyl(rg, flangeGeo, cableBlackMat, 0.16, 0.18, 0, 0.40, d * 0.26, 0, 0, Math.PI * 0.5, 'crt-housing')
  }
  buildRack(-7.4, 2.7, 0.62, 2.78, 2.12, 4)
  buildRack(-2.6, 6.5, 2.58, 0.62, 2.12, 4)

  // ------------------------------------------------------------------
  // 5. Exposed Overhead Piping, Conduits, Wall Risers & Breaker Cabinet
  // ------------------------------------------------------------------
  // East-West dual main steam pipes + EMT conduit runs under timber joists
  addPipeRun(group, -7.85, 3.06, -5.0, 7.85, 3.06, -5.0, 0.068, rustMat, {flangeCount: 4})
  addPipeRun(group, -7.85, 3.06, -4.74, 7.85, 3.06, -4.74, 0.044, steelMat, {flangeCount: 4})
  addPipeRun(group, -7.85, 3.04, 2.15, 7.85, 3.04, 2.15, 0.058, copperMat, {flangeCount: 4})
  addPipeRun(group, -7.85, 3.12, -1.65, 7.85, 3.12, -1.65, 0.024, steelMat, {flangeCount: 3})
  // North-South feeder runs
  addPipeRun(group, -4.0, 2.94, -6.95, -4.0, 2.94, 6.95, 0.046, rustMat, {flangeCount: 3})
  addPipeRun(group, 5.2, 2.94, -6.95, 5.2, 2.94, 6.95, 0.052, steelMat, {flangeCount: 3})

  // Vertical wall drop risers + gauges + gate valves
  addPipeRun(group, 7.72, 0.05, 2.15, 7.72, 3.04, 2.15, 0.040, copperMat, {flangeCount: 2})
  addPipeRun(group, 7.72, 0.05, -1.65, 7.72, 3.12, -1.65, 0.024, steelMat, {flangeCount: 2})
  addHandwheelValve(group, 7.72, 1.48, 2.15, 0, -Math.PI * 0.5, Math.PI * 0.5)
  addPressureGauge(group, 7.72, 1.88, 2.15, -Math.PI * 0.5, true)
  addPipeRun(group, -7.75, 0.05, -5.0, -7.75, 3.06, -5.0, 0.054, rustMat, {flangeCount: 2})
  addHandwheelValve(group, -7.75, 1.40, -5.0, 0, Math.PI * 0.5, Math.PI * 0.5)

  // Ceiling C-channel hanger brackets & threaded rods supporting main runs
  for (const hx of [-5.8, -2.0, 2.0, 5.8]) {
    for (const hz of [-4.87, 2.15]) {
      rustBracketBatch.add(hx, 3.22, hz, 0.04, 0.36, 0.04)
      rustBracketBatch.add(hx, 2.98, hz, 0.14, 0.04, 0.36)
    }
  }

  // Riveted Electrical Breaker Cabinet on West wall (-7.82, 1.55, -2.0)
  const breaker = new THREE.Group()
  breaker.name = 'breaker-cabinet'
  breaker.position.set(-7.82, 1.55, -2.0)
  group.add(breaker)
  const brkWM = makeWorldMatrix(-7.82, 1.55, -2.0)
  addBox(breaker, darkIronMat, 0.28, 1.12, 0.78, 0, 0, 0, 0, 0, 0, 'metal-cabinet', true)
  addBox(breaker, steelMat, 0.04, 1.02, 0.68, 0.15, 0, 0, 0, 0, 0, 'metal-cabinet')
  addBox(breaker, stripeMat, 0.02, 0.11, 0.60, 0.175, 0.42, 0, 0, 0, 0, 'metal-cabinet')
  addBox(breaker, crtDarkMat, 0.05, 0.16, 0.05, 0.18, 0.0, 0.24, 0, 0, 0, 'metal-cabinet')
  ledBatch.addLocal(brkWM, 0.178, 0.24, -0.18, 0.014, 0.028, 0.028, 0, 0, 0, '#55ff99')
  ledBatch.addLocal(brkWM, 0.178, 0.24, -0.10, 0.014, 0.028, 0.028, 0, 0, 0, '#ff4d4d')
  for (let i = 0; i < 6; i++) {
    louverBatch.addLocal(brkWM, 0.178, -0.34 + i * 0.032, 0, 0.014, 0.014, 0.44)
  }
  addPipeRun(group, -7.82, 2.11, -2.20, -7.82, 3.12, -2.20, 0.022, steelMat, {flangeCount: 1})
  addPipeRun(group, -7.82, 2.11, -1.80, -7.82, 3.12, -1.80, 0.022, steelMat, {flangeCount: 1})
  addCable(group, [[-7.74, 0.99, -2.0], [-7.66, 0.72, -1.78], [-7.78, 0.46, -1.48], [-7.78, 0.02, -1.48]], 0.020, cableBlackMat, 14)

  // ------------------------------------------------------------------
  // 6. Caged Factory Pendant Lamp (0, 2.9, 0) & 4 Bulkhead Wall Fixtures
  // ------------------------------------------------------------------
  const pendant = new THREE.Group()
  pendant.name = 'factory-pendant-lamp'
  pendant.position.set(0, 2.9, 0)
  group.add(pendant)
  addCyl(pendant, flangeGeo, darkIronMat, 0.14, 0.05, 0, 0.47, 0, 0, 0, 0, 'lamp-fixture')
  addCyl(pendant, cylSmallGeo, cableBlackMat, 0.016, 0.42, 0, 0.27, 0, 0, 0, 0, 'lamp-fixture')
  addCyl(pendant, flangeGeo, crtBeigeMat, 0.048, 0.10, 0, 0.12, 0, 0, 0, 0, 'lamp-fixture')
  const shadeGeo = track(new THREE.CylinderGeometry(0.08, 0.34, 0.16, lean ? 10 : 18, 1, true))
  const shadeMat = mkMetal({
    color: '#384642', roughness: 0.36, metalness: 0.72, side: THREE.DoubleSide,
  }, 'lamp-fixture')
  const shade = new THREE.Mesh(shadeGeo, shadeMat)
  shade.position.y = 0.09
  pendant.add(shade)
  const pBulb = new THREE.Mesh(bulbGeo, bulbGlassMat)
  pBulb.position.y = -0.02
  pendant.add(pBulb)
  const cageRing = new THREE.Mesh(wireRingGeo, steelMat)
  cageRing.position.y = -0.04
  cageRing.rotation.x = Math.PI * 0.5
  cageRing.scale.setScalar(0.13)
  pendant.add(cageRing)
  for (let i = 0; i < 4; i++) {
    const rib = new THREE.Mesh(wireRingGeo, steelMat)
    rib.position.y = -0.03
    rib.rotation.y = (i * Math.PI) / 4
    rib.scale.set(0.13, 0.14, 0.13)
    pendant.add(rib)
  }

  const bulkheadSpecs = [
    {x: 0.0, y: 2.38, z: -6.92, ry: 0},
    {x: 7.92, y: 2.38, z: 0.85, ry: -Math.PI * 0.5},
    {x: -3.2, y: 2.38, z: 6.92, ry: Math.PI},
    {x: -7.92, y: 2.38, z: 0.25, ry: Math.PI * 0.5},
  ]
  for (const b of bulkheadSpecs) {
    const bg = new THREE.Group()
    bg.position.set(b.x, b.y, b.z)
    bg.rotation.y = b.ry
    group.add(bg)
    const bWM = makeWorldMatrix(b.x, b.y, b.z, 0, b.ry, 0)
    addBox(bg, darkIronMat, 0.34, 0.22, 0.09, 0, 0, 0.04, 0, 0, 0, 'lamp-fixture')
    addCyl(bg, unitSphereGeo, bulkheadGlassMat, 0.09, 0.075, 0, 0, 0.10, Math.PI * 0.5, 0, 0, 'lamp-fixture')
    const guard = new THREE.Mesh(wireRingGeo, steelMat)
    guard.position.set(0, 0, 0.14)
    guard.scale.set(0.12, 0.09, 0.12)
    bg.add(guard)
    addBox(bg, steelMat, 0.26, 0.015, 0.015, 0, 0, 0.16, 0, 0, 0, 'lamp-fixture')
    for (const sx of [-0.14, 0.14]) for (const sy of [-0.08, 0.08]) {
      boltBatch.addLocal(bWM, sx, sy, 0.092, 0.5, 0.8, 0.5, Math.PI * 0.5, 0, 0)
    }
  }

  // ------------------------------------------------------------------
  // 7. Attach Greebles onto Existing 7 Wall Cabinets & Exit Bulkhead
  // ------------------------------------------------------------------
  if (cabinetMeshes && typeof cabinetMeshes.values === 'function') {
    for (const cab of cabinetMeshes.values()) {
      const nid = cab.userData?.basementBox
      const cg = new THREE.Group()
      cg.userData.greebleOverlay = true
      cg.userData.basementBox = nid
      cg.position.copy(cab.position)
      cg.rotation.copy(cab.rotation)
      group.add(cg)
      const cWM = makeWorldMatrix(cab.position.x, cab.position.y, cab.position.z, cab.rotation.x, cab.rotation.y, cab.rotation.z)
      // Door bezel trim, hinges, padlock hasp, corner ears, conduit stub
      addBox(cg, steelMat, 0.58, 0.03, 0.04, 0, 0.32, 0.14, 0, 0, 0, 'metal-cabinet')
      addBox(cg, steelMat, 0.58, 0.03, 0.04, 0, -0.32, 0.14, 0, 0, 0, 'metal-cabinet')
      addBox(cg, rustMat, 0.05, 0.14, 0.05, 0.19, 0.0, 0.16, 0, 0, 0, 'metal-cabinet')
      addCyl(cg, cylSmallGeo, steelMat, 0.018, 0.08, -0.26, 0.18, 0.15, 0, 0, 0, 'metal-cabinet')
      addCyl(cg, cylSmallGeo, steelMat, 0.018, 0.08, -0.26, -0.18, 0.15, 0, 0, 0, 'metal-cabinet')
      addCyl(cg, cylSmallGeo, steelMat, 0.018, 0.52, 0.0, 0.58, 0.0, 0, 0, 0, 'metal-pipe')
      for (let i = 0; i < 4; i++) {
        louverBatch.addLocal(cWM, -0.06, 0.18 - i * 0.028, 0.148, 0.24, 0.012, 0.016)
      }
      for (const sx of [-0.25, 0.25]) for (const sy of [-0.28, 0.28]) {
        boltBatch.addLocal(cWM, sx, sy, 0.152, 0.5, 0.8, 0.5, Math.PI * 0.5, 0, 0)
      }
    }
  }

  if (exitGroup) {
    const exAdd = new THREE.Group()
    exAdd.name = 'exit-greebles'
    exAdd.userData.basementExit = true
    // Steel stair side stringers & anti-slip tread nosings
    for (const sx of [-0.94, 0.94]) {
      addBox(exAdd, darkIronMat, 0.06, 0.22, 2.15, sx, 0.86, -0.78, -0.68, 0, 0, 'metal-cabinet')
      // Handrail stanchions + tubular top rail
      addCyl(exAdd, cylSmallGeo, rustMat, 0.024, 0.95, sx, 0.52, 0.02, 0, 0, 0, 'metal-pipe')
      addCyl(exAdd, cylSmallGeo, rustMat, 0.024, 0.95, sx, 1.92, -1.55, 0, 0, 0, 'metal-pipe')
      addPipeRun(exAdd, sx, 1.00, 0.02, sx, 2.38, -1.55, 0.026, steelMat, {flangeCount: 1})
    }
    for (let i = 0; i < 6; i++) {
      addBox(exAdd, steelMat, 1.88, 0.03, 0.06, 0, 0.265 + i * 0.28, -i * 0.32 + 0.18, 0, 0, 0, 'metal-cabinet')
    }
    // Bulkhead door iron cross-braces & heavy strap hinges
    addBox(exAdd, darkIronMat, 1.86, 0.10, 0.04, 0, 2.35, -1.60, 0, 0, 0, 'metal-cabinet')
    addBox(exAdd, darkIronMat, 1.86, 0.10, 0.04, 0, 1.25, -1.60, 0, 0, 0, 'metal-cabinet')
    addBox(exAdd, rustMat, 0.42, 0.07, 0.05, -0.72, 2.35, -1.58, 0, 0, 0, 'metal-cabinet')
    addBox(exAdd, rustMat, 0.42, 0.07, 0.05, -0.72, 1.25, -1.58, 0, 0, 0, 'metal-cabinet')
    // Caged green exit bulkhead lamp housing
    addCyl(exAdd, unitSphereGeo, exitGlassMat, 0.08, 0.065, 0, 2.58, -1.42, Math.PI * 0.5, 0, 0, 'lamp-fixture')
    const exGuard = new THREE.Mesh(wireRingGeo, steelMat)
    exGuard.position.set(0, 2.58, -1.39)
    exGuard.scale.set(0.11, 0.08, 0.11)
    exAdd.add(exGuard)
    // Exit sign frame brackets
    addBox(exAdd, steelMat, 1.82, 0.04, 0.06, 0, 3.11, -1.45, 0, 0, 0, 'metal-cabinet')
    addBox(exAdd, steelMat, 1.82, 0.04, 0.06, 0, 2.69, -1.45, 0, 0, 0, 'metal-cabinet')
    exAdd.traverse(o => { o.userData.basementExit = true })
    exitGroup.add(exAdd)
    attachedToExternal.push(exAdd)
  }

  // Finalize all InstancedMesh batches
  const batchCounts = {
    bolts: boltBatch.items.length,
    brackets: rustBracketBatch.items.length,
    louvers: louverBatch.items.length,
    fittings: brassFittingBatch.items.length,
    keycaps: keycapBatch.items.length,
    leds: ledBatch.items.length,
  }
  boltBatch.build()
  rustBracketBatch.build()
  louverBatch.build()
  brassFittingBatch.build()
  keycapBatch.build()
  ledBatch.build()

  function syncLightLevels() {
    for (const entry of lights) {
      entry.light.intensity = enabled ? (kidMode ? entry.kid : entry.adult) : 0
    }
  }

  function setEnabled(on) {
    enabled = Boolean(on)
    group.visible = enabled
    for (const ext of attachedToExternal) ext.visible = enabled
    syncLightLevels()
  }

  function syncState(state) {
    if (!state) return
    kidMode = Boolean(state.kidMode)
    allStopped = Boolean(state.allStopped)
    primaryCrt.syncState(state)
    diagCrt.syncState(state)
    emberMat.emissiveIntensity = kidMode ? 0.30 : 1.35
    primaryScreenMat.emissiveIntensity = kidMode ? 0.85 : 1.15
    diagScreenMat.emissiveIntensity = kidMode ? 0.78 : 1.05
    syncLightLevels()
  }

  function update(dt, {frozen = false} = {}) {
    if (!enabled || frozen || allStopped) return
    const step = Math.max(0, Math.min(0.05, Number.isFinite(dt) ? dt : 0))
    animAge += step
    // Strict <= 1.5 Hz CRT cursor & waveform step (photosensitive-safe)
    const blinkStep = Math.floor(animAge * 1.5)
    if (blinkStep !== lastBlinkStep) {
      lastBlinkStep = blinkStep
      const on = blinkStep % 2 === 0
      primaryCrt.setCursorBlink(on)
      diagCrt.setCursorBlink(on)
    }
  }

  setEnabled(true)

  const crtLightTargets = [
    {pos: new THREE.Vector3(5.92, 1.48, 2.28), dir: new THREE.Vector3(-0.90, -0.18, -0.43).normalize(), color: '#55ff99', range: 2.8, radius: 0.78},
    {pos: new THREE.Vector3(1.69, 1.36, -6.22), dir: new THREE.Vector3(0.05, -0.18, 0.98).normalize(), color: '#ffbf59', range: 2.5, radius: 0.68},
  ]

  return {
    group,
    setEnabled,
    syncState,
    update,
    getMetalMaterials: () => metalMats.slice(),
    getPendantGroup: () => pendant,
    getCrtLightInfo: () => crtLightTargets,
    getStats: () => ({
      enabled,
      instances: batchCounts,
      totalInstances: Object.values(batchCounts).reduce((a, b) => a + b, 0),
    }),
    dispose() {
      for (const ext of attachedToExternal) ext.removeFromParent()
      attachedToExternal.length = 0
      group.removeFromParent()
      for (const d of disposables) {
        try { d.dispose?.() } catch { /* ignore */ }
      }
      disposables.length = 0
    },
  }
}
