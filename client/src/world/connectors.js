// Spatial storytelling connectors: central spiral staircase, structural branch walkways,
// 15 spline energy/steam/molten conduits, and a fixed-size pool of travelling energy orbs.
import {CONNECTIONS, ZONE_BY_ID} from './zones.js'
import {THEMES, normalizeTheme} from './themes.js'

const ORB_POOL_MAX = 96
const TAU = Math.PI * 2

function midpointArc(THREE, a, b, lift, zBow) {
  const mid = a.clone().add(b).multiplyScalar(0.5)
  mid.y += lift
  mid.z += zBow
  return new THREE.CatmullRomCurve3([a, mid, b])
}

export function buildConnectors(THREE, {mats, initialTheme = 'arcane', lean = false} = {}) {
  const group = new THREE.Group()
  group.name = 'connectors'
  const geos = []
  const localMats = []
  const trackGeo = g => { geos.push(g); return g }
  const trackMat = m => { localMats.push(m); return m }

  // 1. Central hollowed trunk spiral staircase (Y = 0.2 .. 18.8)
  const stairsGroup = new THREE.Group()
  stairsGroup.name = 'spiral-staircase'
  const stepCount = lean ? 28 : 42
  const stepGeo = trackGeo(new THREE.BoxGeometry(0.92, 0.1, 0.42))
  const stairInst = new THREE.InstancedMesh(stepGeo, mats.wood, stepCount)
  const dummy = new THREE.Object3D()
  const railPoints = []
  for (let i = 0; i < stepCount; i++) {
    const t = i / (stepCount - 1)
    const y = 0.35 + t * 18.6
    const a = -0.65 + t * TAU * 2.2
    const r = 2.18 - t * 0.52
    dummy.position.set(Math.sin(a) * r, y, Math.cos(a) * r + 0.35)
    dummy.rotation.set(0, a + Math.PI / 2, 0)
    dummy.scale.setScalar(1)
    dummy.updateMatrix()
    stairInst.setMatrixAt(i, dummy.matrix)
    railPoints.push(new THREE.Vector3(Math.sin(a) * (r + 0.44), y + 0.52, Math.cos(a) * (r + 0.44) + 0.35))
  }
  stairInst.instanceMatrix.needsUpdate = true
  stairsGroup.add(stairInst)
  const railGeo = trackGeo(new THREE.TubeGeometry(new THREE.CatmullRomCurve3(railPoints), lean ? 36 : 64, 0.045, 6, false))
  stairsGroup.add(new THREE.Mesh(railGeo, mats.brass))
  group.add(stairsGroup)

  // 2. Structural branch walkways from spine to side platforms
  const walkways = new THREE.Group()
  walkways.name = 'branch-walkways'
  for (const id of ['creative', 'browser', 'notes', 'telemetry', 'security', 'arcade', 'sound', 'comms']) {
    const z = ZONE_BY_ID[id]
    if (!z) continue
    const sx = z.pos[0] > 0 ? 1.85 : -1.85
    const a = new THREE.Vector3(sx, z.pos[1] - 0.15, 0.4)
    const b = new THREE.Vector3(z.pos[0] + (z.pos[0] > 0 ? -z.radius * 0.78 : z.radius * 0.78), z.pos[1] + 0.06, z.pos[2])
    const curve = midpointArc(THREE, a, b, 0.45, 0.25)
    const tubeGeo = trackGeo(new THREE.TubeGeometry(curve, lean ? 10 : 16, 0.2, 6, false))
    walkways.add(new THREE.Mesh(tubeGeo, mats.wood))
  }
  group.add(walkways)

  // 3. Pulsing storytelling conduits matching CONNECTIONS
  const conduitsGroup = new THREE.Group()
  conduitsGroup.name = 'data-conduits'
  const kindMats = {}
  const initTheme = THEMES[normalizeTheme(initialTheme)]
  for (const [kind, hex] of Object.entries(initTheme.conduits)) {
    kindMats[kind] = trackMat(new THREE.MeshStandardMaterial({
      color: hex,
      emissive: hex,
      emissiveIntensity: kind === 'molten' ? 1.65 : kind === 'bridge' ? 0.25 : 0.95,
      roughness: kind === 'pneumatic' || kind === 'bridge' ? 0.55 : 0.25,
      metalness: kind === 'pneumatic' ? 0.65 : 0.2,
    }))
  }

  const curves = []
  const curveByPair = new Map()
  for (const conn of CONNECTIONS) {
    const zA = ZONE_BY_ID[conn.from]
    const zB = ZONE_BY_ID[conn.to]
    if (!zA || !zB) continue
    const a = new THREE.Vector3(zA.pos[0], zA.pos[1] + 0.45, zA.pos[2] - 0.25)
    const b = new THREE.Vector3(zB.pos[0], zB.pos[1] + 0.45, zB.pos[2] - 0.25)
    const lift = conn.kind === 'neural' ? 1.2 : conn.kind === 'molten' ? -0.45 : 0.55
    const zBow = conn.kind === 'ward' ? 1.25 : conn.kind === 'energy' ? -0.35 : 0.45
    const curve = midpointArc(THREE, a, b, lift, zBow)
    const radius = conn.kind === 'molten' ? 0.14 : conn.kind === 'pneumatic' ? 0.11 : conn.kind === 'energy' ? 0.1 : 0.075
    const geo = trackGeo(new THREE.TubeGeometry(curve, lean ? 14 : 22, radius, 6, false))
    const mesh = new THREE.Mesh(geo, kindMats[conn.kind] ?? kindMats.energy)
    mesh.userData.connection = conn.id
    conduitsGroup.add(mesh)
    const rec = {conn, curve}
    curves.push(rec)
    curveByPair.set(`${conn.from}->${conn.to}`, rec)
    curveByPair.set(`${conn.to}->${conn.from}`, {conn, curve, reverse: true})
  }
  group.add(conduitsGroup)

  // 4. Pooled ambient travelling orbs + event-triggered pulse bursts (<= 96 instances)
  const orbGeo = trackGeo(new THREE.OctahedronGeometry(0.18, 0))
  const orbMat = trackMat(new THREE.MeshBasicMaterial({color: '#ffffff', toneMapped: false}))
  const orbs = new THREE.InstancedMesh(orbGeo, orbMat, ORB_POOL_MAX)
  orbs.frustumCulled = false
  orbs.count = 0
  group.add(orbs)

  const ambientCount = Math.min(36, curves.length * 2)
  const activePulses = []
  const tmpPos = new THREE.Vector3()
  const tmpColor = new THREE.Color()
  const orbDummy = new THREE.Object3D()
  let currentTheme = initTheme.id
  let disposed = false

  function pulse(fromZoneId, toZoneId, colorHex = null) {
    if (disposed) return false
    const direct = curveByPair.get(`${fromZoneId}->${toZoneId}`)
    if (direct) {
      activePulses.push({
        curve: direct.curve,
        reverse: Boolean(direct.reverse),
        t: 0,
        speed: 0.78,
        color: colorHex ?? THEMES[currentTheme].conduits[direct.conn.kind] ?? '#8cecff',
      })
    } else {
      const zA = ZONE_BY_ID[fromZoneId]
      const zB = ZONE_BY_ID[toZoneId]
      if (!zA || !zB) return false
      const a = new THREE.Vector3(zA.pos[0], zA.pos[1] + 0.85, zA.pos[2])
      const b = new THREE.Vector3(zB.pos[0], zB.pos[1] + 0.85, zB.pos[2])
      activePulses.push({
        curve: midpointArc(THREE, a, b, 2.1, 1.4),
        reverse: false,
        t: 0,
        speed: 0.65,
        color: colorHex ?? '#ffd878',
      })
    }
    if (activePulses.length > ORB_POOL_MAX - ambientCount) activePulses.shift()
    return true
  }

  function setTheme(themeId) {
    if (disposed) return
    const next = THEMES[normalizeTheme(themeId)]
    currentTheme = next.id
    for (const [kind, hex] of Object.entries(next.conduits)) {
      const m = kindMats[kind]
      if (!m) continue
      m.color.set(hex)
      m.emissive.set(hex)
    }
  }

  function update(dt, time, {frozen = false, telemetryLive = false, activeZones = null} = {}) {
    if (disposed) return
    const palette = THEMES[currentTheme].conduits
    const activeSet = activeZones instanceof Set ? activeZones : Array.isArray(activeZones) ? new Set(activeZones) : null
    let n = 0
    for (let i = 0; i < curves.length && n < ambientCount; i++) {
      const rec = curves[i]
      const isTelemetryFlow = telemetryLive && (rec.conn.id === 'kernel_telemetry' || rec.conn.id === 'telemetry_hive')
      const isActiveJobFlow = Boolean(activeSet && (activeSet.has(rec.conn.from) || activeSet.has(rec.conn.to)))
      if (!isTelemetryFlow && !isActiveJobFlow) continue
      for (let slot = 0; slot < 2 && n < ambientCount; slot++) {
        const u = (time * 0.18 + slot * 0.5 + (i % 5) * 0.09) % 1
        rec.curve.getPointAt(u, tmpPos)
        orbDummy.position.copy(tmpPos)
        orbDummy.rotation.set(time * 1.4 + i + slot, time * 0.9, 0)
        orbDummy.scale.setScalar(rec.conn.kind === 'molten' ? 1.15 : 0.85)
        orbDummy.updateMatrix()
        orbs.setMatrixAt(n, orbDummy.matrix)
        orbs.setColorAt(n, tmpColor.set(palette[rec.conn.kind] ?? '#ffffff'))
        n++
      }
    }
    for (let i = activePulses.length - 1; i >= 0; i--) {
      const p = activePulses[i]
      if (!frozen) p.t += dt * p.speed
      if (p.t >= 1) { activePulses.splice(i, 1); continue }
      if (n >= ORB_POOL_MAX) continue
      const u = p.reverse ? 1 - p.t : p.t
      p.curve.getPointAt(u, tmpPos)
      orbDummy.position.copy(tmpPos)
      orbDummy.rotation.set(p.t * 8, p.t * 11, 0)
      orbDummy.scale.setScalar(1.65 - p.t * 0.45)
      orbDummy.updateMatrix()
      orbs.setMatrixAt(n, orbDummy.matrix)
      orbs.setColorAt(n, tmpColor.set(p.color))
      n++
    }
    orbs.count = n
    orbs.instanceMatrix.needsUpdate = true
    if (n > 0 && orbs.instanceColor) orbs.instanceColor.needsUpdate = true
  }

  return {
    group,
    count: curves.length,
    pulse,
    setTheme,
    update,
    dispose() {
      if (disposed) return
      disposed = true
      for (const g of geos) g.dispose()
      for (const m of localMats) m.dispose()
    },
  }
}
