// Distant Pixelated Wildlife Critters (copied from Coach game arcade/hold/assets) + Ambient Glowing Winged Bugs.
// Adds rich living depth, scale, and atmosphere across far ridges, water banks, biomes, city outskirts, and World Tree canopy.
import {tagAsciiMaterial} from '../../../../scaffold/interface/genesis/arena/realm-ascii-shader.mjs'

export const PIXEL_CRITTER_SPECIES = Object.freeze([
  {id: 'deer',   frames: 6, w: 1.9, h: 1.5, speed: 2.2, fps: 8,  tint: '#d9b89c'},
  {id: 'fox',    frames: 6, w: 1.3, h: 0.9, speed: 2.7, fps: 10, tint: '#f08a5d'},
  {id: 'wolf',   frames: 6, w: 1.6, h: 1.1, speed: 2.9, fps: 9,  tint: '#a4b4cc'},
  {id: 'rabbit', frames: 6, w: 0.85, h: 0.7, speed: 2.1, fps: 11, tint: '#d4b494'},
  {id: 'boar',   frames: 6, w: 1.35, h: 0.95, speed: 1.9, fps: 8, tint: '#a88472'},
  {id: 'bear',   frames: 6, w: 2.1, h: 1.55, speed: 1.5, fps: 7, tint: '#947868'},
])

function loadCritterTexture(THREE, id, frames) {
  if (typeof document === 'undefined') return null
  const tpl = document.getElementById('critter-' + id)
  if (!tpl) return null
  const b64 = tpl.innerHTML.trim()
  if (!b64) return null
  const img = new Image()
  const tex = new THREE.Texture(img)
  tex.colorSpace = THREE.SRGBColorSpace
  tex.magFilter = THREE.NearestFilter
  tex.minFilter = THREE.NearestFilter
  tex.wrapS = THREE.RepeatWrapping
  tex.wrapT = THREE.ClampToEdgeWrapping
  tex.repeat.set(1 / frames, 1)
  img.onload = () => { tex.needsUpdate = true }
  img.src = 'data:image/png;base64,' + b64
  return tex
}

/**
 * Spawns distant animated pixelated creatures copied from Coach game across far ridges, water edges, and biome outskirts
 * (farther away in the micro-ASCII LOD zone for atmospheric depth and living scale).
 */
export function createDistantPixelCritters({THREE, scene, ground, lean = false, seed = 2026}) {
  const group = new THREE.Group()
  group.name = 'distant-pixel-critters'
  scene.add(group)

  const count = lean ? 14 : 26
  const planeGeo = new THREE.PlaneGeometry(1, 1)
  const ownedMats = []
  const ownedTex = []
  const agents = []

  // Distant scenic rings: far meadow ridges, pond banks, outer hills & alien outskirts (strictly away from player spawn)
  const zones = [
    {cx: 62, cz: 34, rMin: 14, rMax: 28},  // Pond far bank
    {cx: 56, cz: -28, rMin: 12, rMax: 34}, // Wilderness hills
    {cx: -78, cz: -42, rMin: 10, rMax: 24}, // Outer City park edge
    {cx: -82, cz: 26, rMin: 10, rMax: 26}, // Far reflecting-water edge
    {cx: 20, cz: -58, rMin: 12, rMax: 28}, // Distant northern ridge
  ]

  let s = seed >>> 0
  const rand = () => {
    s = (s + 0x6d2b79f5) | 0
    let t = Math.imul(s ^ (s >>> 15), 1 | s)
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296
  }

  for (let i = 0; i < count; i++) {
    const sp = PIXEL_CRITTER_SPECIES[i % PIXEL_CRITTER_SPECIES.length]
    const z = zones[i % zones.length]
    const ang = rand() * Math.PI * 2
    const rad = z.rMin + rand() * (z.rMax - z.rMin)
    const hx = z.cx + Math.cos(ang) * rad
    const hz = z.cz + Math.sin(ang) * rad

    const tex = loadCritterTexture(THREE, sp.id, sp.frames)
    if (tex) ownedTex.push(tex)
    const mat = new THREE.MeshBasicMaterial({
      color: new THREE.Color(tex ? '#ffffff' : sp.tint),
      map: tex,
      alphaTest: tex ? 0.42 : 0,
      side: THREE.DoubleSide,
    })
    tagAsciiMaterial(mat, 'character')
    ownedMats.push(mat)

    const mesh = new THREE.Mesh(planeGeo, mat)
    mesh.scale.set(sp.w, sp.h, 1)
    mesh.position.set(hx, ground(hx, hz) + sp.h * 0.5, hz)
    mesh.frustumCulled = false
    group.add(mesh)

    agents.push({
      species: sp,
      mesh,
      tex,
      x: hx, z: hz,
      homeX: hx, homeZ: hz,
      goalX: hx + (rand() - 0.5) * 16,
      goalZ: hz + (rand() - 0.5) * 16,
      wait: rand() * 1.5,
      frameT: rand() * sp.frames,
      dirX: 1,
    })
  }

  return {
    group,
    agents,
    setBiomeTint(hex) {
      const tint = new THREE.Color(hex || '#ffffff').lerp(new THREE.Color('#ffffff'), 0.55)
      for (const m of ownedMats) m.color.copy(tint)
    },
    update(dt, cameraPos, frozen = false) {
      if (frozen) return
      for (const a of agents) {
        a.recoil = Math.max(0,(a.recoil || 0)-dt*3.5)
        if (a.recoil>.9 && cameraPos) {
          const dx=a.x-cameraPos.x, dz=a.z-cameraPos.z, d=Math.hypot(dx,dz) || 1
          a.goalX=a.homeX+dx/d*12; a.goalZ=a.homeZ+dz/d*12; a.wait=0
        }
        let moving = false
        if (a.wait > 0) {
          a.wait -= dt
          if (a.wait <= 0) {
            const ang = (a.frameT * 2.1 + a.x) % (Math.PI * 2)
            a.goalX = a.homeX + Math.cos(ang) * 12
            a.goalZ = a.homeZ + Math.sin(ang) * 12
          }
        } else {
          const dx = a.goalX - a.x, dz = a.goalZ - a.z, d = Math.hypot(dx, dz)
          if (d < 0.6) {
            a.wait = 1.2 + (Math.abs(a.x) % 2.4)
          } else {
            moving = true
            const step = Math.min(d, a.species.speed * dt)
            a.x += (dx / d) * step
            a.z += (dz / d) * step
            a.dirX = dx >= 0 ? 1 : -1
          }
        }

        // Advance 6-frame pixelated run strip
        if (a.tex) {
          if (moving) a.frameT = (a.frameT + dt * a.species.fps) % a.species.frames
          const f = Math.floor(a.frameT)
          const inv = 1 / a.species.frames
          a.tex.repeat.x = a.dirX < 0 ? inv : -inv
          a.tex.offset.x = a.dirX < 0 ? f * inv : (f + 1) * inv
        }

        const gy = ground(a.x, a.z)
        a.mesh.position.set(a.x, gy + a.species.h * (0.48+.2*a.recoil) + (moving ? Math.abs(Math.sin(a.frameT * 1.4)) * 0.08 : 0), a.z)
        if (cameraPos) {
          a.mesh.rotation.y = Math.atan2(cameraPos.x - a.x, cameraPos.z - a.z)
        }
      }
    },
    dispose() {
      group.removeFromParent()
      planeGeo.dispose()
      for (const m of ownedMats) m.dispose()
      for (const t of ownedTex) t.dispose()
    },
  }
}

/**
 * Instanced tiny glowing winged bugs / fireflies / moths drifting above water reflections, biomes, and World Tree canopy.
 * Adds rich atmospheric depth & subtle ambient motion in 2 draw calls.
 */
export function createAmbientBugs({
  THREE,
  scene,
  count = 84,
  zones = null,
  ground = () => 0,
  primary = '#8fffe0',
  accent = '#ffd87a',
  lean = false,
}) {
  const n = lean ? Math.min(48, count) : count
  const group = new THREE.Group()
  group.name = 'ambient-winged-bugs'
  scene.add(group)

  const bodyGeo = new THREE.OctahedronGeometry(0.065, 0)
  const wingGeo = new THREE.PlaneGeometry(0.24, 0.09)
  const bodyMat = new THREE.MeshBasicMaterial({color: new THREE.Color(primary)})
  const wingMat = new THREE.MeshBasicMaterial({color: new THREE.Color(accent), side: THREE.DoubleSide})
  tagAsciiMaterial(bodyMat, 'atmosphere')
  tagAsciiMaterial(wingMat, 'atmosphere')

  const bodies = new THREE.InstancedMesh(bodyGeo, bodyMat, n)
  const wings = new THREE.InstancedMesh(wingGeo, wingMat, n * 2)
  bodies.frustumCulled = false
  wings.frustumCulled = false
  group.add(bodies, wings)

  const defaultZones = zones ?? [
    {cx: -40, cz: -12, rx: 32, rz: 28, yMin: 1.0, yMax: 9.0},  // City Plaza & Reflecting Basin
    {cx: 56, cz: -14, rx: 34, rz: 32, yMin: 0.8, yMax: 8.5},   // Wilderness & Flora
    {cx: 62, cz: 34, rx: 16, rz: 16, yMin: 0.4, yMax: 4.5},    // Reflecting Pond surface
    {cx: 32, cz: 42, rx: 18, rz: 18, yMin: 1.2, yMax: 7.5},    // Homestead outskirts
  ]

  const bugs = []
  const c = new THREE.Color()
  for (let i = 0; i < n; i++) {
    const z = defaultZones[i % defaultZones.length]
    const a = (i * 2.39996) % (Math.PI * 2)
    const r = 0.25 + ((i * 37) % 100) / 130
    const hx = z.cx + Math.cos(a) * z.rx * r
    const hz = z.cz + Math.sin(a) * z.rz * r
    const hy = z.yMin + ((i * 53) % 100) / 100 * (z.yMax - z.yMin)
    bugs.push({
      hx, hy, hz,
      ampX: 1.2 + (i % 5) * 0.55,
      ampY: 0.45 + (i % 4) * 0.22,
      ampZ: 1.2 + ((i + 2) % 5) * 0.55,
      freq: 0.55 + (i % 7) * 0.14,
      phase: i * 1.17,
      scale: 0.75 + (i % 4) * 0.25,
    })
    c.set(i % 2 === 0 ? primary : accent)
    bodies.setColorAt(i, c)
    wings.setColorAt(i * 2, c)
    wings.setColorAt(i * 2 + 1, c)
  }
  if (bodies.instanceColor) bodies.instanceColor.needsUpdate = true
  if (wings.instanceColor) wings.instanceColor.needsUpdate = true

  const dummy = new THREE.Object3D()
  let time = 0, lastPose = null

  return {
    group,
    count: n,
    setPalette(pHex, aHex) {
      bodyMat.color.set(pHex || '#8fffe0')
      wingMat.color.set(aHex || '#ffd87a')
    },
    update(dt, frozen = false) {
      if (!frozen) time += dt
      const stationary = time === lastPose
      let changed = false
      for (let i = 0; i < n; i++) {
        const b = bugs[i]
        // Ground can move after a crater or a reset while the animation is paused.
        if (stationary && ground(b.x, b.z) === b.floor) continue
        changed = true
        const t = time * b.freq + b.phase
        const x = b.hx + Math.sin(t) * b.ampX
        const z = b.hz + Math.cos(t * 0.85) * b.ampZ
        b.x = x
        b.z = z
        b.floor = ground(x, z)
        const y = b.floor + b.hy + Math.sin(t * 2.1) * b.ampY
        const yaw = Math.atan2(Math.cos(t) * b.ampX, -Math.sin(t * 0.85) * b.ampZ)
        const pulse = b.scale * (0.8 + 0.35 * Math.sin(time * 4.5 + b.phase))

        dummy.position.set(x, y, z)
        dummy.rotation.set(0, yaw, 0)
        dummy.scale.setScalar(pulse)
        dummy.updateMatrix()
        bodies.setMatrixAt(i, dummy.matrix)

        const flap = Math.sin(time * 22 + b.phase * 3) * 0.75
        for (let w = 0; w < 2; w++) {
          const s = w === 0 ? -1 : 1
          dummy.position.set(x + Math.cos(yaw) * s * 0.08 * pulse, y + 0.02, z - Math.sin(yaw) * s * 0.08 * pulse)
          dummy.rotation.set(0.15, yaw, s * (0.3 + flap))
          dummy.scale.setScalar(pulse)
          dummy.updateMatrix()
          wings.setMatrixAt(i * 2 + w, dummy.matrix)
        }
      }
      if (!changed) return
      lastPose = time
      bodies.instanceMatrix.needsUpdate = true
      wings.instanceMatrix.needsUpdate = true
    },
    dispose() {
      group.removeFromParent()
      bodyGeo.dispose(); wingGeo.dispose()
      bodyMat.dispose(); wingMat.dispose()
    },
  }
}
