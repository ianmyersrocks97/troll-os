// Steps 4, 7 & 10 of 16:
// - Step 4: GPU-instanced environmental debris (~3,200 objects in 6 InstancedMesh draw calls)
// - Step 7: Subsurface Scattering (melting candles, ectoplasmic growths / KidMode crystal moss, frosted window glass)
// - Step 10: Real 2D Voronoi convex cell fracture (Sutherland-Hodgman clipping + ExtrudeGeometry shards)
// Zero network fetches; ALL-STOP freezes all flames, SSS pulses, and flying Voronoi shards.

import {THREE} from '../stage.js'
import {buildVoronoiCells2D} from './haunt-data.js'
export {buildVoronoiCells2D}

const TWO_PI = Math.PI * 2

function mulberry32(seed) {
  let a = seed >>> 0
  return () => {
    a |= 0; a = (a + 0x6d2b79f5) | 0
    let t = Math.imul(a ^ (a >>> 15), 1 | a)
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296
  }
}

function makePaperTexture(track) {
  if (typeof document === 'undefined' || !document.createElement) return null
  const c = document.createElement('canvas')
  c.width = 128; c.height = 160
  const g = c.getContext('2d')
  g.fillStyle = '#ddd3b8'
  g.fillRect(0, 0, 128, 160)
  g.fillStyle = '#332d26'
  g.fillRect(14, 14, 78, 10)
  g.fillStyle = '#554d42'
  for (let y = 36; y < 140; y += 12) {
    g.fillRect(14, y, 40 + ((y * 17) % 60), 4)
  }
  // Redacted bar & rust corner stain
  g.fillStyle = '#181818'
  g.fillRect(18, 70, 82, 9)
  g.fillStyle = 'rgba(110, 62, 28, 0.25)'
  g.beginPath(); g.arc(108, 142, 34, 0, TWO_PI); g.fill()
  const tex = track(new THREE.CanvasTexture(c))
  tex.colorSpace = THREE.SRGBColorSpace
  return tex
}

function makeFrostedGlassTexture(track) {
  if (typeof document === 'undefined' || !document.createElement) return null
  const c = document.createElement('canvas')
  c.width = 256; c.height = 128
  const g = c.getContext('2d')
  g.fillStyle = '#8fa4b8'
  g.fillRect(0, 0, 256, 128)
  for (let i = 0; i < 650; i++) {
    const x = (i * 53) % 256, y = (i * 97) % 128
    g.fillStyle = i % 2 ? 'rgba(220,235,248,0.18)' : 'rgba(55,65,75,0.20)'
    g.fillRect(x, y, 4 + (i % 10), 3 + (i % 6))
  }
  // Grime streaks from top
  const gr = g.createLinearGradient(0, 0, 0, 128)
  gr.addColorStop(0, 'rgba(38,44,36,0.52)')
  gr.addColorStop(0.5, 'rgba(38,44,36,0.15)')
  gr.addColorStop(1, 'rgba(32,38,30,0.48)')
  g.fillStyle = gr
  g.fillRect(0, 0, 256, 128)
  const tex = track(new THREE.CanvasTexture(c))
  tex.colorSpace = THREE.SRGBColorSpace
  return tex
}

// Voronoi cell generator imported & re-exported from haunt-data.js (pure zero-THREE module)

function makeCurvedPaperGeo(track) {
  const g = new THREE.PlaneGeometry(0.21, 0.27, 2, 3)
  const p = g.attributes.position
  for (let i = 0; i < p.count; i++) {
    const x = p.getX(i), y = p.getY(i)
    p.setZ(i, Math.sin(y * 16.0) * 0.012 + Math.abs(x) * 0.04)
  }
  g.rotateX(-Math.PI * 0.5)
  g.computeVertexNormals()
  return track(g)
}

function makeLeafGeo(track) {
  const s = new THREE.Shape()
  s.moveTo(0, -0.07)
  s.quadraticCurveTo(0.05, -0.02, 0.035, 0.03)
  s.quadraticCurveTo(0.015, 0.07, 0, 0.085)
  s.quadraticCurveTo(-0.015, 0.07, -0.035, 0.03)
  s.quadraticCurveTo(-0.05, -0.02, 0, -0.07)
  const g = new THREE.ShapeGeometry(s, 3)
  g.rotateX(-Math.PI * 0.5)
  return track(g)
}

export function createBasementDebrisFx({scene, lean = false, windowAnchors = [], monsterMatGetter = null} = {}) {
  const disposables = []
  const track = x => { if (x) disposables.push(x); return x }
  const rng = mulberry32(20261231)

  let debrisEnabled = false
  let sssEnabled = false
  let voronoiEnabled = false
  let kidMode = false
  let animAge = 0
  const torchPos = new THREE.Vector3(0, 1.55, 0)
  const torchDir = new THREE.Vector3(0, 0, -1)

  // ==================================================================
  // Step 4: GPU-Instanced Environmental Debris (~3,200 objects, 6 calls)
  // ==================================================================
  const debrisGroup = new THREE.Group()
  debrisGroup.name = 'instanced-debris'
  debrisGroup.visible = false
  scene.add(debrisGroup)

  const paperTex = makePaperTexture(track)
  const counts = lean
    ? {paper: 110, glass: 240, rubble: 320, leaves: 220, flakes: 200, litter: 150}
    : {paper: 240, glass: 580, rubble: 760, leaves: 480, flakes: 440, litter: 320}

  const pickClusterPos = (mode) => {
    if (mode === 'window' && windowAnchors.length > 0 && rng() < 0.72) {
      const wa = windowAnchors[Math.floor(rng() * windowAnchors.length)]
      const spread = 2.6
      return [
        Math.max(-7.5, Math.min(7.5, wa.pos[0] + wa.normal[0] * (0.4 + rng() * 2.2) + (rng() - 0.5) * spread)),
        Math.max(-6.5, Math.min(6.5, wa.pos[2] + wa.normal[2] * (0.4 + rng() * 2.2) + (rng() - 0.5) * spread)),
      ]
    }
    if (mode === 'wall' && rng() < 0.68) {
      const side = Math.floor(rng() * 4)
      if (side === 0) return [(rng() - 0.5) * 14.8, -6.7 + rng() * 2.0]
      if (side === 1) return [(rng() - 0.5) * 14.8, 6.7 - rng() * 2.0]
      if (side === 2) return [-7.7 + rng() * 2.0, (rng() - 0.5) * 12.8]
      return [7.7 - rng() * 2.0, (rng() - 0.5) * 12.8]
    }
    return [(rng() - 0.5) * 14.6, (rng() - 0.5) * 12.6]
  }

  const buildDebrisMesh = (geo, mat, count, setup) => {
    const im = track(new THREE.InstancedMesh(geo, mat, count))
    im.frustumCulled = false
    const o = new THREE.Object3D()
    const col = new THREE.Color()
    for (let i = 0; i < count; i++) {
      setup(i, o, col)
      o.updateMatrix()
      im.setMatrixAt(i, o.matrix)
      im.setColorAt(i, col)
    }
    im.instanceMatrix.needsUpdate = true
    if (im.instanceColor) im.instanceColor.needsUpdate = true
    debrisGroup.add(im)
    return im
  }

  // 1. Scattered redacted paperwork
  buildDebrisMesh(
    makeCurvedPaperGeo(track),
    track(new THREE.MeshStandardMaterial({map: paperTex, roughness: 0.9, side: THREE.DoubleSide})),
    counts.paper,
    (i, o, col) => {
      const [x, z] = i < counts.paper * 0.12 ? [6.2 + (rng() - 0.5) * 1.9, 2.4 + (rng() - 0.5) * 0.7] : pickClusterPos('floor')
      const onBench = i < counts.paper * 0.12
      o.position.set(x, onBench ? 0.923 + rng() * 0.008 : 0.012 + rng() * 0.018, z)
      o.rotation.set((rng() - 0.5) * 0.08, rng() * TWO_PI, (rng() - 0.5) * 0.08)
      const s = 0.56 + rng() * 0.44
      o.scale.set(s, 1, s)
      col.setHSL(0.11 + rng() * 0.03, 0.22, 0.46 + rng() * 0.20)
    }
  )
  // 2. Broken glass shards beneath windows & edges
  buildDebrisMesh(
    track(new THREE.TetrahedronGeometry(0.055, 0)),
    track(new THREE.MeshPhysicalMaterial({color: '#cbe3f2', roughness: 0.12, metalness: 0.15, transparent: true, opacity: 0.72, clearcoat: 1.0})),
    counts.glass,
    (_i, o, col) => {
      const [x, z] = pickClusterPos('window')
      o.position.set(x, 0.012 + rng() * 0.015, z)
      o.rotation.set(rng() * Math.PI, rng() * TWO_PI, rng() * Math.PI)
      o.scale.set(0.6 + rng() * 1.7, 0.22 + rng() * 0.25, 0.6 + rng() * 1.4)
      col.setRGB(0.75 + rng() * 0.22, 0.86 + rng() * 0.12, 0.92 + rng() * 0.08)
    }
  )
  // 3. Fallen drywall chunks & brick rubble
  buildDebrisMesh(
    track(new THREE.DodecahedronGeometry(0.048, 0)),
    track(new THREE.MeshStandardMaterial({color: '#8f8476', roughness: 0.95})),
    counts.rubble,
    (_i, o, col) => {
      const [x, z] = pickClusterPos('wall')
      o.position.set(x, 0.02 + rng() * 0.022, z)
      o.rotation.set(rng() * Math.PI, rng() * TWO_PI, rng() * Math.PI)
      const s = 0.55 + rng() * 1.5
      o.scale.set(s, s * (0.42 + rng() * 0.45), s * (0.7 + rng() * 0.5))
      const isBrick = rng() < 0.35
      if (isBrick) col.setHSL(0.04 + rng() * 0.03, 0.36, 0.36 + rng() * 0.14)
      else col.setHSL(0.09, 0.10, 0.46 + rng() * 0.22)
    }
  )
  // 4. Blown dead leaves & organic litter
  buildDebrisMesh(
    makeLeafGeo(track),
    track(new THREE.MeshStandardMaterial({color: '#7a5230', roughness: 0.92, side: THREE.DoubleSide})),
    counts.leaves,
    (_i, o, col) => {
      const [x, z] = pickClusterPos('window')
      o.position.set(x, 0.015 + rng() * 0.018, z)
      o.rotation.set((rng() - 0.5) * 0.25, rng() * TWO_PI, (rng() - 0.5) * 0.25)
      const s = 0.8 + rng() * 0.95
      o.scale.set(s, 1, s)
      col.setHSL(0.06 + rng() * 0.05, 0.42 + rng() * 0.18, 0.28 + rng() * 0.18)
    }
  )
  // 5. Peeling paint/plaster flakes & wood splinters
  buildDebrisMesh(
    track(new THREE.BoxGeometry(0.08, 0.008, 0.04)),
    track(new THREE.MeshStandardMaterial({color: '#b8ae98', roughness: 0.92})),
    counts.flakes,
    (_i, o, col) => {
      const [x, z] = pickClusterPos('wall')
      o.position.set(x, 0.012 + rng() * 0.014, z)
      o.rotation.set((rng() - 0.5) * 0.18, rng() * TWO_PI, (rng() - 0.5) * 0.18)
      o.scale.set(0.6 + rng() * 1.4, 1, 0.5 + rng() * 1.2)
      col.setHSL(0.09 + rng() * 0.04, 0.18, 0.55 + rng() * 0.22)
    }
  )
  // 6. Small hardware nuts/bolts, litter scraps & dust tufts
  buildDebrisMesh(
    track(new THREE.BoxGeometry(0.032, 0.022, 0.032)),
    track(new THREE.MeshStandardMaterial({color: '#5a5f66', roughness: 0.72, metalness: 0.45})),
    counts.litter,
    (_i, o, col) => {
      const [x, z] = pickClusterPos('floor')
      o.position.set(x, 0.014 + rng() * 0.012, z)
      o.rotation.set(rng() * Math.PI, rng() * TWO_PI, rng() * Math.PI)
      o.scale.set(0.6 + rng() * 1.4, 0.6 + rng() * 1.0, 0.6 + rng() * 1.4)
      col.setHSL(rng() < 0.4 ? 0.08 : 0.6, 0.16, 0.36 + rng() * 0.28)
    }
  )
  const totalDebrisInstances = Object.values(counts).reduce((a, b) => a + b, 0)

  // ==================================================================
  // Step 7: Subsurface Scattering (candles, ectoplasm/moss, frosted glass)
  // ==================================================================
  const sssGroup = new THREE.Group()
  sssGroup.name = 'sss-materials'
  sssGroup.visible = false
  scene.add(sssGroup)

  const makeSssMaterial = (baseColor, sssColor, {thickness = 1.0, opacity = 1.0, map = null, emissive = 0.0} = {}) => {
    const uniforms = {
      uBaseColor: {value: new THREE.Color(baseColor)},
      uSssColor: {value: new THREE.Color(sssColor)},
      uTorchPos: {value: torchPos.clone()},
      uTorchDir: {value: torchDir.clone()},
      uBulbPos: {value: new THREE.Vector3(0, 2.9, 0)},
      uTime: {value: 0},
      uThickness: {value: thickness},
      uOpacity: {value: opacity},
      uEmissive: {value: emissive},
      uHasMap: {value: map ? 1.0 : 0.0},
      uMap: {value: map},
    }
    return track(new THREE.ShaderMaterial({
      uniforms,
      transparent: opacity < 0.999,
      side: opacity < 0.999 ? THREE.DoubleSide : THREE.FrontSide,
      vertexShader: /* glsl */`
        varying vec3 vWs;
        varying vec3 vNormalWs;
        varying vec2 vUv;
        void main() {
          vUv = uv;
          vec4 wp = modelMatrix * vec4(position, 1.0);
          vWs = wp.xyz;
          vNormalWs = normalize(mat3(modelMatrix) * normal);
          gl_Position = projectionMatrix * viewMatrix * wp;
        }
      `,
      fragmentShader: /* glsl */`
        uniform vec3 uBaseColor, uSssColor, uTorchPos, uTorchDir, uBulbPos;
        uniform float uTime, uThickness, uOpacity, uEmissive, uHasMap;
        uniform sampler2D uMap;
        varying vec3 vWs;
        varying vec3 vNormalWs;
        varying vec2 vUv;
        void main() {
          vec3 N = normalize(vNormalWs) * (gl_FrontFacing ? 1.0 : -1.0);
          vec3 V = normalize(cameraPosition - vWs);
          vec3 base = uBaseColor;
          if (uHasMap > 0.5) base *= texture2D(uMap, vUv).rgb;

          // Flashlight wrapped diffuse + backlit view-dependent subsurface scatter
          vec3 toTorch = uTorchPos - vWs;
          float dT = length(toTorch);
          vec3 LT = toTorch / max(dT, 1e-4);
          float spot = smoothstep(0.62, 0.95, dot(-LT, normalize(uTorchDir)));
          float attT = (0.35 + 1.8 * spot) / (1.0 + 0.07 * dT * dT);
          float wrapT = clamp((dot(N, LT) + 0.65) / 1.65, 0.0, 1.0);
          vec3 transDirT = normalize(LT + N * 0.45);
          float backT = pow(clamp(dot(V, -transDirT), 0.0, 1.0), 2.5) * uThickness;

          // Overhead pendant / moonlight backlight SSS
          vec3 toBulb = uBulbPos - vWs;
          float dB = length(toBulb);
          vec3 LB = toBulb / max(dB, 1e-4);
          float attB = 1.6 / (1.0 + 0.05 * dB * dB);
          float wrapB = clamp((dot(N, LB) + 0.55) / 1.55, 0.0, 1.0);
          vec3 transDirB = normalize(LB + N * 0.4);
          float backB = pow(clamp(dot(V, -transDirB), 0.0, 1.0), 2.2) * uThickness;

          // Rim fresnel scatter glow
          float rim = pow(1.0 - max(dot(N, V), 0.0), 2.6);
          float pulse = 0.90 + 0.10 * sin(uTime * 2.2 + vWs.x * 3.1 + vWs.z * 2.7);
          vec3 col = base * (0.20 + 0.65 * (wrapT * attT + wrapB * attB));
          col += uSssColor * ((backT * attT + backB * attB) * 1.15 + rim * 0.42 + uEmissive) * pulse;
          gl_FragColor = vec4(col, uOpacity);
        }
      `,
    }))
  }

  const waxMat = makeSssMaterial('#dfd2b4', '#ff9433', {thickness: 1.45, emissive: 0.48})
  const ectoMat = makeSssMaterial('#2f6f58', '#52ffb8', {thickness: 1.6, opacity: 0.86, emissive: 0.55})
  const glassTex = makeFrostedGlassTexture(track)
  const frostedMat = makeSssMaterial('#8ca4ba', '#a8d0ff', {thickness: 1.8, opacity: 0.48, map: glassTex, emissive: 0.22})
  const flameMat = track(new THREE.MeshBasicMaterial({color: '#ffd06b'}))
  const wickMat = track(new THREE.MeshBasicMaterial({color: '#1b1815'}))
  const candleLights = []

  const candleGeo = track(new THREE.CylinderGeometry(0.032, 0.038, 0.20, lean ? 8 : 12))
  const dripGeo = track(new THREE.SphereGeometry(0.044, 8, 6))
  const flameGeo = track(new THREE.ConeGeometry(0.016, 0.068, 7))
  const candleSpots = [
    [5.52, 0.918, 2.72], [5.44, 0.918, 2.64], [5.58, 0.918, 2.61],
    [1.82, 1.01, -6.18], [1.92, 1.01, -6.24],
    [0.85, 0.29, 6.45],
    [4.65, 0.01, -5.05], [4.76, 0.01, -4.96],
  ]
  const flames = []
  candleSpots.forEach(([x, y, z], i) => {
    const hScale = 0.65 + (i % 3) * 0.26
    const cm = new THREE.Mesh(candleGeo, waxMat)
    cm.position.set(x, y + 0.10 * hScale, z)
    cm.scale.set(1, hScale, 1)
    sssGroup.add(cm)
    const puddle = new THREE.Mesh(dripGeo, waxMat)
    puddle.position.set(x, y + 0.012, z)
    puddle.scale.set(1.35, 0.25, 1.35)
    sssGroup.add(puddle)
    const fl = new THREE.Mesh(flameGeo, flameMat)
    fl.position.set(x, y + 0.20 * hScale + 0.038, z)
    fl.userData.baseY = fl.position.y
    fl.userData.phase = i * 1.4
    sssGroup.add(fl)
    flames.push(fl)
    if (i === 0 || i === 3 || i === 6) {
      const pl = new THREE.PointLight('#ffa64a', 1.25, 4.0, 1.6)
      pl.position.set(x, y + 0.28, z)
      sssGroup.add(pl)
      candleLights.push({light: pl, base: 1.25})
    }
  })

  // Ectoplasmic / organic growths along damp corners & pipe joints (switches to crystal moss in KidMode!)
  const ectoGeo = track(new THREE.IcosahedronGeometry(0.18, 2))
  const ectoSpots = [
    [-7.65, 0.05, -3.55, 1.4, 0.45, 1.2],
    [7.60, 0.05, 1.95, 1.2, 0.40, 1.1],
    [5.85, 0.05, -4.55, 1.1, 0.35, 1.3],
    [-4.2, 0.04, 6.65, 1.5, 0.38, 1.0],
    [2.65, 0.04, -6.55, 1.3, 0.35, 1.0],
    [0.15, 0.04, 0.45, 0.9, 0.28, 0.85],
  ]
  for (const [x, y, z, sx, sy, sz] of ectoSpots) {
    const em = new THREE.Mesh(ectoGeo, ectoMat)
    em.position.set(x, y, z)
    em.scale.set(sx, sy, sz)
    sssGroup.add(em)
  }

  // Frosted / grimy cracked window glass panes inside the 3 window frames
  const paneGeo = track(new THREE.PlaneGeometry(1.62, 0.68))
  for (const wa of windowAnchors) {
    const pm = new THREE.Mesh(paneGeo, frostedMat)
    pm.position.set(wa.pos[0] + wa.normal[0] * 0.015, wa.pos[1], wa.pos[2] + wa.normal[2] * 0.015)
    pm.rotation.y = wa.axis === 'x' ? (wa.normal[2] > 0 ? 0 : Math.PI) : (wa.normal[0] > 0 ? Math.PI * 0.5 : -Math.PI * 0.5)
    sssGroup.add(pm)
  }

  // ==================================================================
  // Step 10: Real 2D Voronoi Fracture for 4 Breakable Props
  // ==================================================================
  const voronoiGroup = new THREE.Group()
  voronoiGroup.name = 'voronoi-breakables'
  voronoiGroup.visible = false
  scene.add(voronoiGroup)

  const glassBreakMat = track(new THREE.MeshPhysicalMaterial({
    color: '#6b8fa8', roughness: 0.16, metalness: 0.08, transparent: true, opacity: 0.28, clearcoat: 0.8,
  }))
  const crtBreakMat = track(new THREE.MeshStandardMaterial({color: '#5a5348', roughness: 0.78, metalness: 0.15}))
  const woodBreakMat = track(new THREE.MeshStandardMaterial({color: '#6e4f32', roughness: 0.90}))

  const breakableSpecs = [
    {id: 'breakable-window-glass', pos: [3.85, 2.64, 6.94], rotY: Math.PI, w: 1.56, h: 0.66, d: 0.025, cells: 14, mat: glassBreakMat, seed: 101},
    {id: 'breakable-glass-case', pos: [6.96, 1.14, 2.24], rotY: -1.95, w: 0.34, h: 0.42, d: 0.22, cells: 12, mat: glassBreakMat, seed: 202},
    {id: 'breakable-spare-crt', pos: [-6.15, 0.72, 1.85], rotY: 1.4, w: 0.56, h: 0.46, d: 0.36, cells: 12, mat: crtBreakMat, seed: 303},
    {id: 'breakable-wood-crate', pos: [-5.25, 0.62, 5.45], rotY: 0.25, w: 0.95, h: 0.88, d: 0.06, cells: 14, mat: woodBreakMat, seed: 404},
  ]

  const breakables = []
  const activeShards = []

  for (const spec of breakableSpecs) {
    const holder = new THREE.Group()
    holder.position.set(spec.pos[0], spec.pos[1], spec.pos[2])
    holder.rotation.y = spec.rotY
    voronoiGroup.add(holder)

    // Intact mesh
    const intact = new THREE.Mesh(track(new THREE.BoxGeometry(spec.w, spec.h, spec.d)), spec.mat)
    holder.add(intact)

    // Pre-generate real extruded Voronoi convex shard meshes (hidden until fractured)
    const shardRoot = new THREE.Group()
    shardRoot.visible = false
    holder.add(shardRoot)

    const cells = buildVoronoiCells2D(spec.w, spec.h, spec.cells, spec.seed)
    const shards = cells.map((cell, idx) => {
      const shape = new THREE.Shape()
      cell.poly.forEach(([px, py], pi) => {
        if (pi === 0) shape.moveTo(px, py); else shape.lineTo(px, py)
      })
      shape.closePath()
      const extGeo = track(new THREE.ExtrudeGeometry(shape, {depth: spec.d, bevelEnabled: false}))
      extGeo.translate(0, 0, -spec.d * 0.5)
      const sm = new THREE.Mesh(extGeo, spec.mat)
      sm.userData.restPos = new THREE.Vector3(cell.centroid[0], cell.centroid[1], 0)
      sm.position.copy(sm.userData.restPos)
      shardRoot.add(sm)
      return {
        mesh: sm,
        vel: new THREE.Vector3(),
        angVel: new THREE.Vector3(),
        seed: idx * 1.37 + spec.seed,
        landed: false,
      }
    })

    breakables.push({
      spec,
      holder,
      intact,
      shardRoot,
      shards,
      fractured: false,
    })
  }

  function fractureProp(id = null, impulseDir = null) {
    let hit = 0
    for (const b of breakables) {
      if (id && b.spec.id !== id) continue
      if (b.fractured) continue
      b.fractured = true
      b.intact.visible = false
      b.shardRoot.visible = true
      const dir = impulseDir ? impulseDir.clone().normalize() : new THREE.Vector3(0, 0.25, 1).normalize()
      for (const s of b.shards) {
        const rx = Math.sin(s.seed * 3.1) * 1.8
        const ry = 0.8 + Math.abs(Math.cos(s.seed * 2.3)) * 2.1
        const rz = Math.cos(s.seed * 4.7) * 1.8
        s.vel.set(dir.x * 2.4 + rx, dir.y * 1.5 + ry, dir.z * 2.4 + rz)
        s.angVel.set(Math.sin(s.seed) * 7.5, Math.cos(s.seed * 1.7) * 7.5, Math.sin(s.seed * 2.9) * 6.5)
        s.landed = false
        activeShards.push(s.mesh)
      }
      hit++
    }
    return hit
  }

  function resetFractures() {
    activeShards.length = 0
    for (const b of breakables) {
      b.fractured = false
      b.intact.visible = true
      b.shardRoot.visible = false
      for (const s of b.shards) {
        s.mesh.position.copy(s.mesh.userData.restPos)
        s.mesh.rotation.set(0, 0, 0)
        s.vel.set(0, 0, 0)
        s.angVel.set(0, 0, 0)
        s.landed = false
      }
    }
  }

  function fractureNearest(worldPos, maxDist = 3.2, impulseDir = null) {
    let best = null, bestD = maxDist
    for (const b of breakables) {
      if (b.fractured) continue
      const d = Math.hypot(worldPos.x - b.spec.pos[0], worldPos.z - b.spec.pos[2])
      if (d < bestD) { bestD = d; best = b }
    }
    return best ? fractureProp(best.spec.id, impulseDir) : 0
  }

  function syncState(state) {
    if (!state) return
    kidMode = Boolean(state.kidMode)
    // KidMode turns paranormal ectoplasm into cheerful glowing crystal moss
    ectoMat.uniforms.uBaseColor.value.set(kidMode ? '#3b7b9e' : '#2f6f58')
    ectoMat.uniforms.uSssColor.value.set(kidMode ? '#7fe8ff' : '#52ffb8')
    waxMat.uniforms.uEmissive.value = kidMode ? 0.55 : 0.48
    for (const cl of candleLights) cl.light.intensity = sssEnabled ? (kidMode ? 1.0 : cl.base) : 0
    const mMat = monsterMatGetter?.()
    if (mMat?.uniforms?._SssStrength) mMat.uniforms._SssStrength.value = sssEnabled ? 1.0 : 0.0
  }

  function update(dt, {frozen = false, torchPosIn = null, torchDirIn = null} = {}) {
    if (torchPosIn) {
      torchPos.copy(torchPosIn)
      waxMat.uniforms.uTorchPos.value.copy(torchPosIn)
      ectoMat.uniforms.uTorchPos.value.copy(torchPosIn)
      frostedMat.uniforms.uTorchPos.value.copy(torchPosIn)
    }
    if (torchDirIn) {
      torchDir.copy(torchDirIn)
      waxMat.uniforms.uTorchDir.value.copy(torchDirIn)
      ectoMat.uniforms.uTorchDir.value.copy(torchDirIn)
      frostedMat.uniforms.uTorchDir.value.copy(torchDirIn)
    }
    const mMat = monsterMatGetter?.()
    if (mMat?.uniforms?._SssStrength) mMat.uniforms._SssStrength.value = sssEnabled ? 1.0 : 0.0
    if (frozen) return
    const step = Math.max(0, Math.min(0.05, Number.isFinite(dt) ? dt : 0))
    animAge += step

    if (sssEnabled) {
      waxMat.uniforms.uTime.value = animAge
      ectoMat.uniforms.uTime.value = animAge
      frostedMat.uniforms.uTime.value = animAge
      // Gentle <= 2 Hz candle flame flicker
      for (const fl of flames) {
        const w = 1 + 0.14 * Math.sin(animAge * 10.5 + fl.userData.phase) * Math.sin(animAge * 3.1)
        fl.scale.set(0.92 + 0.08 * w, w, 0.92 + 0.08 * w)
      }
      for (const cl of candleLights) {
        const f = 1 + 0.08 * Math.sin(Math.floor(animAge * 2.0) * 2.1)
        cl.light.intensity = (kidMode ? 1.0 : cl.base) * f
      }
    }

    if (voronoiEnabled) {
      const worldTmp = new THREE.Vector3()
      for (const b of breakables) {
        if (!b.fractured) continue
        for (const s of b.shards) {
          if (s.landed) continue
          s.vel.y -= 9.2 * step
          s.mesh.position.addScaledVector(s.vel, step)
          s.mesh.rotation.x += s.angVel.x * step
          s.mesh.rotation.y += s.angVel.y * step
          s.mesh.rotation.z += s.angVel.z * step
          s.mesh.getWorldPosition(worldTmp)
          if (worldTmp.y < 0.04) {
            s.mesh.position.y += 0.04 - worldTmp.y
            s.vel.y *= -0.34
            s.vel.x *= 0.68
            s.vel.z *= 0.68
            s.angVel.multiplyScalar(0.62)
            if (Math.abs(s.vel.y) < 0.12 && s.vel.lengthSq() < 0.04) {
              s.landed = true
            }
          }
        }
      }
    }
  }

  return {
    debrisGroup,
    sssGroup,
    voronoiGroup,
    setDebrisEnabled: on => { debrisEnabled = Boolean(on); debrisGroup.visible = debrisEnabled },
    setSssEnabled: on => {
      sssEnabled = Boolean(on)
      sssGroup.visible = sssEnabled
      for (const cl of candleLights) cl.light.intensity = sssEnabled ? (kidMode ? 1.0 : cl.base) : 0
      const mMat = monsterMatGetter?.()
      if (mMat?.uniforms?._SssStrength) mMat.uniforms._SssStrength.value = sssEnabled ? 1.0 : 0.0
    },
    setVoronoiEnabled: on => { voronoiEnabled = Boolean(on); voronoiGroup.visible = voronoiEnabled },
    fractureProp,
    fractureAll: () => fractureProp(null),
    fractureNearest,
    resetFractures,
    getActiveShardMeshes: () => (voronoiEnabled ? activeShards : []),
    syncState,
    update,
    getStats: () => ({
      debrisEnabled,
      totalDebrisInstances,
      sssEnabled,
      voronoiEnabled,
      breakableCount: breakables.length,
      fracturedCount: breakables.filter(b => b.fractured).length,
      activeShardCount: activeShards.length,
    }),
    dispose() {
      debrisGroup.removeFromParent()
      sssGroup.removeFromParent()
      voronoiGroup.removeFromParent()
      for (const d of disposables) {
        try { d.dispose?.() } catch { /* ignore */ }
      }
      disposables.length = 0
    },
  }
}
