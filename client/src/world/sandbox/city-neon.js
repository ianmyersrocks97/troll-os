// Physical HexGenieOS City Neon Dressing & Streetlamps (ported from city-pin-b42edd3/src/world/city/neon.ts & street.ts).
// Places real glowing neon tube frames, vertical corner tubes, projecting blade signs, rooftop neon bands,
// physical kerb streetlamps with glowing heads & overhead cables, and localized neon street PointLights
// directly onto the City skyscrapers & streets — so the neon glow physically emanates from the city itself!
import {tagAsciiMaterial} from '../../../../scaffold/interface/genesis/arena/realm-ascii-shader.mjs'

export const HEXGENIE_NEON_PALETTE = Object.freeze({
  crimson: '#ff3864',
  cyan:    '#18dce8',
  gold:    '#ffc857',
  violet:  '#a468f0',
  warm:    '#ffd68a', // natural warm city streetlamp amber
})
const NEON_ORDER = ['gold', 'cyan', 'crimson', 'violet', 'gold', 'cyan']

/**
 * Builds physical neon tubes, projecting blade signs, chase bulbs, kerb streetlamps & localized PointLights
 * mounted directly onto the City skyscraper towers and plaza streets.
 */
export function createCityNeonDressing({THREE, parentGroup, arenaWorld, lean = false}) {
  const root = new THREE.Group()
  root.name = 'hexgenie-city-neon'
  parentGroup.add(root)

  const ownedGeos = []
  const ownedMats = []
  const trackGeo = g => { ownedGeos.push(g); return g }
  const trackMat = m => { ownedMats.push(m); return m }

  const neonMats = {}
  for (const [k, hex] of Object.entries(HEXGENIE_NEON_PALETTE)) {
    // Balanced emissive glow: crisp localized neon accents that bloom gently without overwhelming regular city colors
    const m = trackMat(new THREE.MeshStandardMaterial({
      color: new THREE.Color(hex),
      emissive: new THREE.Color(hex),
      emissiveIntensity: k === 'warm' ? 1.35 : 1.45,
      roughness: 0.25,
      metalness: 0.28,
    }))
    tagAsciiMaterial(m, 'metal')
    // The narrow neon stroke is authored signage, even though it has no map.
    m.userData.preserveTexture = true
    neonMats[k] = m
  }

  const plateBgMat = trackMat(new THREE.MeshStandardMaterial({
    color: '#171026',
    emissive: '#100820',
    emissiveIntensity: 0.4,
    roughness: 0.6,
    metalness: 0.25,
  }))
  tagAsciiMaterial(plateBgMat, 'stone')
  plateBgMat.userData.surface = 'Ashlar Cut Stone Wall'

  const postMat = trackMat(new THREE.MeshStandardMaterial({
    color: '#342d4a',
    roughness: 0.45,
    metalness: 0.72,
  }))
  tagAsciiMaterial(postMat, 'metal')
  postMat.userData.surface = 'Brushed Steel'
  postMat.userData.detailMask = .4

  const cableMat = trackMat(new THREE.MeshBasicMaterial({color: '#463868'}))
  tagAsciiMaterial(cableMat, 'metal')
  cableMat.userData.surface = 'Fiber Optic Cables'
  cableMat.userData.detailMask = .6

  const boxGeo = trackGeo(new THREE.BoxGeometry(1, 1, 1))
  const cylGeo = trackGeo(new THREE.CylinderGeometry(0.11, 0.14, 1, 7))

  const bannerSpots = [] // where cloth hangs, for cloth.js
  const towerMounts = [] // {group, tower, flickPhase}
  const flickerMeshes = []
  const streetLights = [] // {light, basePower}

  // Each mount and flickering sign keeps its own visibility and picking space.
  // The box stays intact so ray hits identify a piece by its instanceId.
  const batches = [], bar = new THREE.Object3D()
  function mountBars(target, mat, transforms) {
    if (transforms.length === 1) {
      const mesh = new THREE.Mesh(boxGeo, mat)
      mesh.applyMatrix4(transforms[0])
      target.add(mesh)
      return
    }
    const mesh = new THREE.InstancedMesh(boxGeo, mat, transforms.length)
    transforms.forEach((matrix, i) => mesh.setMatrixAt(i, matrix))
    mesh.computeBoundingSphere()
    target.add(mesh)
    batches.push(mesh)
  }
  const barsByParent = new Map()
  function addBar(target, mat, x, y, z, sx, sy, sz, rotY = 0) {
    bar.position.set(x, y, z)
    bar.scale.set(sx, sy, sz)
    bar.rotation.set(0, rotY, 0)
    bar.updateMatrix()
    // Standalone streetlamps span the entire plaza. Keep them independently culled.
    if (target === root) return mountBars(target, mat, [bar.matrix])
    if (!barsByParent.has(target)) barsByParent.set(target, new Map())
    const groups = barsByParent.get(target)
    if (!groups.has(mat)) groups.set(mat, [])
    groups.get(mat).push(bar.matrix.clone())
  }

  // Helper: rectangular neon tube outline + backing plate mounted on a building wall
  function addNeonFrame(target, colKey, cx, cy, cz, w, h, rotY, thickness = 0.14, addPlate = true) {
    const g = new THREE.Group()
    g.position.set(cx, cy, cz)
    g.rotation.y = rotY
    const mat = neonMats[colKey] ?? neonMats.cyan
    if (addPlate) addBar(g, plateBgMat, 0, 0, -0.06, w, h, 0.08)
    addBar(g, mat, 0, h / 2, 0.02, w + thickness, thickness, thickness)
    addBar(g, mat, 0, -h / 2, 0.02, w + thickness, thickness, thickness)
    addBar(g, mat, -w / 2, 0, 0.02, thickness, h, thickness)
    addBar(g, mat, w / 2, 0, 0.02, thickness, h, thickness)
    // Inner glowing glyph bars (mimics vertical neon sign lettering)
    const bars = Math.max(2, Math.floor(h / 0.9))
    for (let b = 0; b < bars; b++) {
      const by = -h * 0.36 + (b / Math.max(1, bars - 1)) * h * 0.72
      const bw = w * (0.45 + ((b * 37) % 10) * 0.04)
      addBar(g, mat, 0, by, 0.03, bw, 0.13, 0.08)
    }
    target.add(g)
    return g
  }

  // 1. Dress every City skyscraper shaft with physical neon tubes, projecting blade signs & rooftop neon bands!
  const towers = arenaWorld.getCitySkyscrapers?.() ?? []
  towers.forEach((tw, i) => {
    const mount = new THREE.Group()
    mount.name = `city-neon-tower-${i}`
    root.add(mount)

    const colA = NEON_ORDER[i % NEON_ORDER.length]
    const colB = NEON_ORDER[(i + 2) % NEON_ORDER.length]
    const hw = tw.w * 0.5 + 0.14
    const hd = tw.d * 0.5 + 0.14
    const groundY = arenaWorld.ground(tw.cx, tw.cz)
    const h = Math.max(4, tw.topY - groundY)

    // Tasteful vertical corner neon accent on 1 corner of alternating towers (lets regular stone/brick facade breathe!)
    const tubeH = Math.max(2.5, h - 1.8)
    const tubeY = groundY + 1.1 + tubeH * 0.5
    if (i % 2 === 0) {
      addBar(mount, neonMats[colA], tw.cx + hw, tubeY, tw.cz + hd, 0.13, tubeH, 0.13)
    } else {
      addBar(mount, neonMats[colB], tw.cx - hw, tubeY, tw.cz + hd, 0.12, tubeH * 0.72, 0.12)
    }

    // Subtle rooftop neon cornice strip on front/back rim of hero towers
    if (h > 7.0) {
      addBar(mount, neonMats[colA], tw.cx, tw.topY - 0.16, tw.cz + hd, tw.w + 0.22, 0.14, 0.13)
      if (i % 2 === 0) addBar(mount, neonMats[colB], tw.cx + hw, tw.topY - 0.16, tw.cz, 0.13, 0.14, tw.d + 0.22)
    }

    // Projecting vertical blade sign on street-facing wall of select buildings
    const bladeY = groundY + Math.min(h * 0.48, 5.4 + (i % 3) * 1.2)
    const bladeH = Math.min(3.6, Math.max(1.9, h * 0.30))
    let blade = null
    if (i % 2 === 0) {
      blade = addNeonFrame(mount, colA, tw.cx + hw + 0.58, bladeY, tw.cz + (i % 2 ? 1.0 : -1.0), 0.95, bladeH, 0, 0.09, true)
      addBar(mount, postMat, tw.cx + hw + 0.24, bladeY + bladeH * 0.28, tw.cz + (i % 2 ? 1.0 : -1.0), 0.54, 0.10, 0.10)
      addBar(mount, postMat, tw.cx + hw + 0.24, bladeY - bladeH * 0.28, tw.cz + (i % 2 ? 1.0 : -1.0), 0.54, 0.10, 0.10)
    }

    // Horizontal shop fascia sign on lower street podium
    const fasciaY = groundY + 3.2
    if (h > 4.5 && i % 2 === 1) {
      addNeonFrame(mount, colB, tw.cx, fasciaY, tw.cz + hd + 0.05, Math.min(tw.w * 0.58, 3.6), 0.88, 0, 0.09, true)
    }

    // Occasional upper-story billboard on tallest towers
    if (h > 11.5 && i % 3 === 0) {
      const upper = addNeonFrame(mount, colB, tw.cx, groundY + h * 0.72, tw.cz - hd - 0.05, Math.min(tw.w * 0.56, 3.8), 1.9, Math.PI, 0.10, true)
      flickerMeshes.push({group: upper, seed: i * 3.7})
    }
    if (blade && i % 4 === 0) flickerMeshes.push({group: blade, seed: i * 1.9})

    // Two long banners flank the street door of every third tower
    if (h > 7 && i % 3 === 0) for (const s of [-1, 1]) {
      const bx = tw.cx + s * tw.w * 0.3, by = groundY + Math.min(h - 0.8, 6.4), bz = tw.cz + hd + 0.55
      addBar(mount, postMat, bx, by + 0.03, bz, 1.9, 0.09, 0.09)
      addBar(mount, postMat, bx, by + 0.03, bz - 0.28, 0.08, 0.08, 0.56)
      bannerSpots.push({x: bx, y: by, z: bz, yaw: 0, width: 1.6, height: 4.4, colour: s > 0 ? '#8a1a26' : '#4c3270', visible: () => mount.visible})
    }

    towerMounts.push({group: mount, tower: tw})
  })
  for (const [target, groups] of barsByParent) {
    for (const [mat, transforms] of groups) mountBars(target, mat, transforms)
  }
  barsByParent.clear()

  // 2. Physical Streetlamps ringing City Plaza, Reflecting Basin & Avenues (warm amber lamps + selective neon accents!)
  const lampCoords = [
    [-51, -11, 'warm'],    [-73, -11, 'cyan'],
    [-51, 11,  'warm'],    [-73, 11,  'warm'],
    [-46, 0,   'warm'],    [-78, 0,   'gold'],
    [-62, -16, 'crimson'], [-62, 16,  'warm'],
    [-40, -18, 'warm'],    [-40, 14,  'violet'],
    [-84, -18, 'cyan'],    [-84, 14,  'warm'],
  ]
  const lampPoints = [], lampHeads = []
  lampCoords.forEach(([lx, lz, colKey], idx) => {
    const gy = arenaWorld.ground(lx, lz)
    const post = new THREE.Mesh(cylGeo, postMat)
    post.scale.set(1, 5.8, 1)
    post.position.set(lx, gy + 2.9, lz)
    root.add(post)

    // Arm cantilevers inward toward plaza center (-62, 0)
    const dx = -62 - lx, dz = 0 - lz
    const d = Math.hypot(dx, dz) || 1
    const hx = lx + (dx / d) * 1.25
    const hz = lz + (dz / d) * 1.25
    const armYaw = Math.atan2(dx, dz)
    addBar(root, postMat, (lx + hx) * 0.5, gy + 5.75, (lz + hz) * 0.5, 0.14, 0.14, 1.35, armYaw)
    // Glowing neon lamp head (emits real bloom!)
    addBar(root, neonMats[colKey], hx, gy + 5.58, hz, 0.45, 0.22, 1.05, armYaw)
    lampPoints.push({x: lx, y: gy + 5.8, z: lz}); lampHeads.push({x: hx, y: gy + 5.5, z: hz, colour: HEXGENIE_NEON_PALETTE[colKey]})
    // Every other post carries a banner low enough to walk into, across the arm so the plaza sees its face
    if (idx % 2 === 0) {
      const px = lx - (dx / d) * 0.85, pz = lz - (dz / d) * 0.85
      addBar(root, postMat, px, gy + 4.7, pz, 0.08, 0.08, 1.7, armYaw)
      bannerSpots.push({x: px, y: gy + 4.66, z: pz, yaw: armYaw + Math.PI / 2, width: 1.3, height: 3.5, colour: idx % 4 ? '#2a4a7c' : '#8a1a26'})
    }

    // Attach real localized PointLight to key perimeter streetlamps (balanced power so regular building/character colors stay rich!)
    const maxLights = lean ? 4 : 6
    if (idx < maxLights) {
      const basePower = colKey === 'warm' ? 30 : 26
      const pl = new THREE.PointLight(HEXGENIE_NEON_PALETTE[colKey], basePower, 30, 1.45)
      pl.position.set(hx, gy + 5.1, hz)
      root.add(pl)
      streetLights.push({light: pl, basePower})
    }
  })

  // Sagging overhead power cables strung between adjacent streetlamps (authentic street.ts silhouette!)
  const cablePairs = [[0, 4], [4, 2], [1, 5], [5, 3], [0, 6], [6, 1], [2, 7], [7, 3]]
  for (const [ia, ib] of cablePairs) {
    const a = lampPoints[ia], b = lampPoints[ib]
    if (!a || !b) continue
    const steps = 6
    const span = []
    let prev = a
    for (let s = 1; s <= steps; s++) {
      const t = s / steps
      const cur = {
        x: a.x + (b.x - a.x) * t,
        y: a.y + (b.y - a.y) * t - 0.65 * 4 * t * (1 - t),
        z: a.z + (b.z - a.z) * t,
      }
      const len = Math.hypot(cur.x - prev.x, cur.y - prev.y, cur.z - prev.z)
      bar.position.set((prev.x + cur.x) * 0.5, (prev.y + cur.y) * 0.5, (prev.z + cur.z) * 0.5)
      bar.scale.set(0.05, 0.05, len)
      bar.lookAt(cur.x, cur.y, cur.z)
      bar.updateMatrix()
      span.push(bar.matrix.clone())
      prev = cur
    }
    mountBars(root, cableMat, span)
  }

  let nightBoost = 1.0
  function setTimeOfDay(isNight) {
    nightBoost = isNight ? 1.15 : 0.60
    for (const [k, m] of Object.entries(neonMats)) {
      m.emissiveIntensity = isNight ? (k === 'warm' ? 1.55 : 1.75) : (k === 'warm' ? 0.95 : 1.15)
    }
    for (const sl of streetLights) {
      sl.light.intensity = sl.basePower * nightBoost
    }
  }

  return {
    root,
    bannerSpots,
    lampHeads,
    towerCount: towerMounts.length,
    lampCount: lampCoords.length,
    lightCount: streetLights.length,
    setTimeOfDay,
    update(t) {
      // Hide a skyscraper's neon dressing when that building collapses!
      if (arenaWorld.pieces?.state) {
        for (const item of towerMounts) {
          const idx = item.tower.sampleIdx
          item.group.visible = idx === undefined ? true : arenaWorld.pieces.state[idx] === 0
        }
      }
      // Subtle authentic cyberpunk sign flicker on selected blade & rooftop signs
      for (const f of flickerMeshes) {
        const wave = Math.sin(t * 7.0 + f.seed) * Math.sin(t * 19.3 + f.seed * 2.1)
        f.group.visible = wave > -0.92
      }
    },
    dispose() {
      root.removeFromParent()
      for (const mesh of batches.splice(0)) mesh.dispose()
      for (const g of ownedGeos) g.dispose()
      for (const m of ownedMats) m.dispose()
    },
  }
}
