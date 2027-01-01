// Steps 5, 6, 8, 13 & 15 of 16:
// - Step 5: Physically based Rayleigh + Mie atmospheric scattering halos & emergency light bleed
// - Step 6: Stormy HDRI night skybox dome with churning clouds, distant sheet lightning, haunted tree silhouettes & PMREM bake
// - Step 8: Volumetric god-ray light shafts (3 moonlight window shafts, pendant cone, CRT glow cones)
// - Step 13: Real-time planar reflections on flooded floor puddles & glossy bloodstain (clear rainwater in KidMode)
// - Step 15: GPU-simulated ambiance particles (~5,500 particles in 5 Points draw calls; zero CPU updates per frame)
// Zero network fetches; ALL-STOP freezes every animated shader uniform completely.

import {THREE} from '../stage.js'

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

export function createBasementAtmosphere({
  scene,
  renderer = null,
  lean = false,
  windowAnchors = [],
  crtLightInfo = [],
  bulbPos = [0, 2.82, 0],
  onSkyboxEnv = null,
} = {}) {
  const disposables = []
  const track = x => { if (x) disposables.push(x); return x }

  let scatteringEnabled = false
  let skyboxEnabled = false
  let shaftsEnabled = false
  let planarEnabled = false
  let particlesEnabled = false
  let kidMode = false
  let animAge = 0

  // ==================================================================
  // Step 5: Atmospheric Scattering (Rayleigh + Mie Henyey-Greenstein halos)
  // ==================================================================
  const scatterGroup = new THREE.Group()
  scatterGroup.name = 'atmospheric-scattering'
  scatterGroup.visible = false
  scene.add(scatterGroup)

  const makeScatterHaloMat = (color, intensity, mieG = 0.72) => track(new THREE.ShaderMaterial({
    uniforms: {
      uColor: {value: new THREE.Color(color)},
      uIntensity: {value: intensity},
      uMieG: {value: mieG},
      uPulse: {value: 1.0},
    },
    transparent: true,
    depthWrite: false,
    blending: THREE.AdditiveBlending,
    side: THREE.DoubleSide,
    vertexShader: /* glsl */`
      varying vec2 vUv;
      void main() {
        vUv = uv;
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
      }
    `,
    fragmentShader: /* glsl */`
      uniform vec3 uColor;
      uniform float uIntensity, uMieG, uPulse;
      varying vec2 vUv;
      void main() {
        vec2 p = vUv * 2.0 - 1.0;
        float r = length(p);
        // Henyey-Greenstein-inspired forward Mie phase radial falloff + Rayleigh soft skirt
        float g2 = uMieG * uMieG;
        float cosTheta = clamp(1.0 - r * r * 0.85, -1.0, 1.0);
        float mie = (1.0 - g2) / (4.0 * 3.14159 * pow(max(1.0 + g2 - 2.0 * uMieG * cosTheta, 0.05), 1.5));
        float edge = smoothstep(1.0, 0.12, r);
        float rayleigh = exp(-r * r * 3.8) * 0.45;
        float a = (mie * 0.24 + rayleigh) * edge * uIntensity * uPulse;
        gl_FragColor = vec4(uColor * a, a);
      }
    `,
  }))

  const haloGeo = track(new THREE.PlaneGeometry(1, 1))
  const windowMoonMats = []
  const emergencyScatterLights = []
  for (let i = 0; i < windowAnchors.length; i++) {
    const wa = windowAnchors[i]
    const ry = wa.axis === 'x' ? (wa.normal[2] > 0 ? 0 : Math.PI) : (wa.normal[0] > 0 ? Math.PI * 0.5 : -Math.PI * 0.5)
    // Cool moonlit Mie halo framing each shattered casement window
    const mMat = makeScatterHaloMat('#7fb2ff', 0.85, 0.74)
    const mMesh = new THREE.Mesh(haloGeo, mMat)
    mMesh.position.set(wa.pos[0] + wa.normal[0] * 0.18, wa.pos[1], wa.pos[2] + wa.normal[2] * 0.18)
    mMesh.rotation.y = ry
    mMesh.scale.set(wa.width * 2.4, wa.height * 2.6, 1)
    scatterGroup.add(mMesh)
    windowMoonMats.push(mMat)

    // Exterior emergency beacon red/amber scatter glow bleeding through East-South & North-East
    if (i === 1 || i === 2) {
      const emMat = makeScatterHaloMat(i === 1 ? '#ff3c28' : '#ff9430', 0.36, 0.70)
      const emMesh = new THREE.Mesh(haloGeo, emMat)
      emMesh.position.set(wa.pos[0] + wa.normal[0] * 0.22, wa.pos[1], wa.pos[2] + wa.normal[2] * 0.22)
      emMesh.rotation.y = ry
      emMesh.scale.set(wa.width * 2.1, wa.height * 2.2, 1)
      scatterGroup.add(emMesh)
      const el = new THREE.PointLight(i === 1 ? '#ff4430' : '#ff9a38', 1.1, 8.5, 1.5)
      el.position.set(wa.pos[0] + wa.normal[0] * 0.55, wa.pos[1] - 0.15, wa.pos[2] + wa.normal[2] * 0.55)
      scatterGroup.add(el)
      emergencyScatterLights.push({mat: emMat, light: el, phase: i * 1.9})
    }
  }
  // Overhead pendant bulb atmospheric Mie halo
  const bulbHaloMat = makeScatterHaloMat('#ffd996', 0.65, 0.68)
  const bulbHalo = new THREE.Mesh(haloGeo, bulbHaloMat)
  bulbHalo.position.set(bulbPos[0], bulbPos[1] - 0.04, bulbPos[2])
  bulbHalo.scale.set(1.65, 1.65, 1)
  scatterGroup.add(bulbHalo)
  // Soft radial atmospheric halos on the 4 bulkhead wall lamps
  const sconceSpots = [
    [0.0, 2.38, -6.74, 0],
    [7.74, 2.38, 0.85, -Math.PI * 0.5],
    [-3.2, 2.38, 6.74, Math.PI],
    [-7.74, 2.38, 0.25, Math.PI * 0.5],
  ]
  const sconceHaloMat = makeScatterHaloMat('#ffb060', 0.42, 0.65)
  for (const [x, y, z, ry] of sconceSpots) {
    const sh = new THREE.Mesh(haloGeo, sconceHaloMat)
    sh.position.set(x, y, z)
    sh.rotation.y = ry
    sh.scale.set(0.95, 0.95, 1)
    scatterGroup.add(sh)
  }

  // ==================================================================
  // Step 6: Stormy HDRI Skybox + Haunted Dead Woods & Urban Decay Ring
  // ==================================================================
  const skyGroup = new THREE.Group()
  skyGroup.name = 'hdri-storm-skybox'
  skyGroup.visible = false
  scene.add(skyGroup)

  const skyMat = track(new THREE.ShaderMaterial({
    side: THREE.BackSide,
    depthWrite: false,
    uniforms: {
      uTime: {value: 0},
      uLightning: {value: 0},
      uKidMode: {value: 0},
    },
    vertexShader: /* glsl */`
      varying vec3 vDir;
      void main() {
        vDir = normalize(position);
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
      }
    `,
    fragmentShader: /* glsl */`
      varying vec3 vDir;
      uniform float uTime, uLightning, uKidMode;
      float hash(vec2 p) { return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453123); }
      float noise(vec2 p) {
        vec2 i = floor(p), f = fract(p);
        f = f * f * (3.0 - 2.0 * f);
        return mix(mix(hash(i), hash(i + vec2(1,0)), f.x), mix(hash(i + vec2(0,1)), hash(i + vec2(1,1)), f.x), f.y);
      }
      float fbm(vec2 p) {
        float s = 0.0, a = 0.5;
        for (int i = 0; i < 4; i++) { s += noise(p) * a; p *= 2.03; a *= 0.5; }
        return s;
      }
      void main() {
        vec3 d = normalize(vDir);
        float elev = clamp(d.y * 0.5 + 0.5, 0.0, 1.0);
        // Stormy HDR night base gradient (brighter misty twilight in KidMode)
        vec3 horizon = mix(vec3(0.08, 0.14, 0.28), vec3(0.26, 0.36, 0.56), uKidMode);
        vec3 zenith = mix(vec3(0.015, 0.025, 0.06), vec3(0.09, 0.14, 0.28), uKidMode);
        vec3 sky = mix(horizon, zenith, smoothstep(0.45, 0.92, elev));

        // Churning layered storm clouds
        vec2 uv = d.xz / (abs(d.y) + 0.25);
        float c1 = fbm(uv * 1.4 + vec2(uTime * 0.045, uTime * 0.022));
        float c2 = fbm(uv * 2.9 - vec2(uTime * 0.06, -uTime * 0.03));
        float cloud = smoothstep(0.32, 0.78, c1 * 0.65 + c2 * 0.35);

        // HDR moonlight disc & silver-blue cloud rim scattering
        vec3 moonDir = normalize(vec3(0.55, 0.42, 0.72));
        float md = max(dot(d, moonDir), 0.0);
        float moonDisc = smoothstep(0.992, 0.996, md);
        float moonHalo = pow(md, 14.0) * 0.9 + pow(md, 90.0) * 2.6;
        vec3 moonCol = vec3(0.76, 0.88, 1.15);
        sky += moonCol * (moonHalo + moonDisc * 3.5);

        vec3 cloudDark = mix(vec3(0.02, 0.03, 0.06), vec3(0.14, 0.20, 0.32), uKidMode);
        vec3 cloudRim = vec3(0.48, 0.64, 0.98) * (0.35 + pow(md, 3.0) * 1.6);
        sky = mix(sky, cloudDark + cloudRim * (1.0 - c2 * 0.55), cloud * 0.78);

        // Distant sheet lightning glow inside storm banks (off in KidMode)
        float boltMask = smoothstep(0.48, 0.82, fbm(uv * 2.2 + vec2(1.4, -0.7))) * smoothstep(0.02, 0.28, d.y);
        sky += vec3(0.95, 1.05, 1.85) * uLightning * boltMask * (1.0 - uKidMode);

        gl_FragColor = vec4(sky, 1.0);
      }
    `,
  }))
  const skyDome = new THREE.Mesh(track(new THREE.SphereGeometry(42, 32, 20)), skyMat)
  skyGroup.add(skyDome)

  // Exterior haunted woods & urban decay silhouettes framed outside the 3 windows
  const silMat = track(new THREE.MeshBasicMaterial({color: '#070a10'}))
  const trunkGeo = track(new THREE.CylinderGeometry(0.18, 0.42, 9.0, 6))
  const blockGeo = track(new THREE.BoxGeometry(1, 1, 1))
  const rng = mulberry32(9911)
  for (let i = 0; i < 22; i++) {
    const a = (i / 22) * TWO_PI
    const dist = 16.5 + rng() * 6.5
    const x = Math.cos(a) * dist, z = Math.sin(a) * dist
    if (i % 3 === 0) {
      // Distant decaying tenement silhouette
      const b = new THREE.Mesh(blockGeo, silMat)
      const bh = 6 + rng() * 10
      b.scale.set(3.5 + rng() * 3.0, bh, 3.5 + rng() * 2.5)
      b.position.set(x, bh * 0.5 - 1.5, z)
      b.rotation.y = rng() * 0.6
      skyGroup.add(b)
    } else {
      // Twisted dead tree trunk & crooked branch
      const t = new THREE.Mesh(trunkGeo, silMat)
      t.position.set(x, 3.2, z)
      t.rotation.set((rng() - 0.5) * 0.14, rng() * TWO_PI, (rng() - 0.5) * 0.18)
      skyGroup.add(t)
      const br = new THREE.Mesh(trunkGeo, silMat)
      br.scale.set(0.35, 0.45, 0.35)
      br.position.set(x + 0.5, 5.2 + rng() * 1.4, z)
      br.rotation.z = (rng() > 0.5 ? 1 : -1) * (0.65 + rng() * 0.4)
      skyGroup.add(br)
    }
  }

  // Bake procedural stormy HDR sky into a PMREM cubemap for Step 6 reflections
  let skyboxEnvTarget = null
  if (renderer && THREE.PMREMGenerator) {
    const pmrem = new THREE.PMREMGenerator(renderer)
    const tmpScene = new THREE.Scene()
    const cloneDome = new THREE.Mesh(new THREE.SphereGeometry(20, 24, 14), skyMat)
    tmpScene.add(cloneDome)
    skyboxEnvTarget = pmrem.fromScene(tmpScene, 0.02)
    cloneDome.geometry.dispose()
    pmrem.dispose()
    track(skyboxEnvTarget)
  }

  // ==================================================================
  // Step 8: Volumetric Light Shafts (windows, pendant bulb, CRT glows)
  // ==================================================================
  const shaftsGroup = new THREE.Group()
  shaftsGroup.name = 'volumetric-light-shafts'
  shaftsGroup.visible = false
  scene.add(shaftsGroup)

  const shaftMats = []
  const makeShaftMat = (color, opacity) => {
    const m = track(new THREE.ShaderMaterial({
      transparent: true,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
      side: THREE.DoubleSide,
      uniforms: {
        uColor: {value: new THREE.Color(color)},
        uOpacity: {value: opacity},
        uTime: {value: 0},
      },
      vertexShader: /* glsl */`
        varying vec2 vUv;
        varying vec3 vNormalWs;
        varying vec3 vWs;
        void main() {
          vUv = uv;
          vec4 wp = modelMatrix * vec4(position, 1.0);
          vWs = wp.xyz;
          vNormalWs = normalize(mat3(modelMatrix) * normal);
          gl_Position = projectionMatrix * viewMatrix * wp;
        }
      `,
      fragmentShader: /* glsl */`
        uniform vec3 uColor;
        uniform float uOpacity, uTime;
        varying vec2 vUv;
        varying vec3 vNormalWs;
        varying vec3 vWs;
        void main() {
          vec3 V = normalize(cameraPosition - vWs);
          float fresnel = pow(abs(dot(normalize(vNormalWs), V)), 1.5);
          // Fade smoothly at top entrance and bottom floor contact
          float axial = smoothstep(0.0, 0.25, vUv.y) * smoothstep(1.0, 0.25, vUv.y);
          float dust = 0.72 + 0.28 * sin(vWs.x * 3.7 + uTime * 0.45) * cos(vWs.y * 4.3 - uTime * 0.35 + vWs.z * 2.1);
          float a = fresnel * axial * dust * uOpacity;
          gl_FragColor = vec4(uColor * a, a);
        }
      `,
    }))
    shaftMats.push(m)
    return m
  }

  const addConeShaft = (origin, dir, length, rTop, rBot, color, opacity) => {
    const g = track(new THREE.CylinderGeometry(rTop, rBot, length, lean ? 12 : 20, 1, true))
    const m = new THREE.Mesh(g, makeShaftMat(color, opacity))
    const dn = new THREE.Vector3(dir[0], dir[1], dir[2]).normalize()
    const mid = new THREE.Vector3(origin[0], origin[1], origin[2]).addScaledVector(dn, length * 0.5)
    m.position.copy(mid)
    m.quaternion.setFromUnitVectors(new THREE.Vector3(0, -1, 0), dn)
    shaftsGroup.add(m)
    return m
  }

  // 3 thick diagonal moonlight god rays pouring from the shattered windows
  for (const wa of windowAnchors) {
    addConeShaft(wa.pos, wa.dirIn, 5.2, 0.42, 1.35, '#8ab8ff', 0.16)
  }
  // Swinging pendant lamp overhead volumetric cone
  const pendantShaft = addConeShaft(bulbPos, [0, -1, 0], 3.1, 0.16, 1.85, '#ffdfa2', 0.11)
  // Green & amber CRT volumetric glow cones
  for (const ci of crtLightInfo) {
    addConeShaft([ci.pos.x, ci.pos.y, ci.pos.z], [ci.dir.x, ci.dir.y, ci.dir.z], ci.range, 0.22, ci.radius, ci.color, 0.085)
  }

  // ==================================================================
  // Step 13: Real-Time Planar Reflections on Flooded Floor Puddles
  // ==================================================================
  const puddleGroup = new THREE.Group()
  puddleGroup.name = 'planar-reflection-puddles'
  puddleGroup.visible = false
  scene.add(puddleGroup)

  const reflScale = lean ? 0.35 : 0.5
  let reflRT = track(new THREE.WebGLRenderTarget(512, 288, {minFilter: THREE.LinearFilter, magFilter: THREE.LinearFilter, depthBuffer: true}))
  const reflCam = new THREE.PerspectiveCamera(68, 16 / 9, 0.08, 60)
  const reflProjView = new THREE.Matrix4()
  const puddlePlaneY = 0.024

  const makePuddleMat = (tint, isBlood = false) => track(new THREE.ShaderMaterial({
    transparent: true,
    depthWrite: false,
    uniforms: {
      tReflection: {value: reflRT.texture},
      uReflMatrix: {value: reflProjView},
      uTint: {value: new THREE.Color(tint)},
      uTime: {value: 0},
      uBlood: {value: isBlood ? 1.0 : 0.0},
    },
    vertexShader: /* glsl */`
      uniform mat4 uReflMatrix;
      varying vec4 vReflCoord;
      varying vec2 vUv;
      varying vec3 vWs;
      void main() {
        vUv = uv;
        vec4 wp = modelMatrix * vec4(position, 1.0);
        vWs = wp.xyz;
        vReflCoord = uReflMatrix * wp;
        gl_Position = projectionMatrix * viewMatrix * wp;
      }
    `,
    fragmentShader: /* glsl */`
      uniform sampler2D tReflection;
      uniform vec3 uTint;
      uniform float uTime, uBlood;
      varying vec4 vReflCoord;
      varying vec2 vUv;
      varying vec3 vWs;
      void main() {
        vec2 p = vUv * 2.0 - 1.0;
        // Organic irregular puddle edge shape
        float wobble = 0.16 * sin(atan(p.y, p.x) * 3.0 + vWs.x) + 0.09 * cos(atan(p.y, p.x) * 5.0 - vWs.z);
        float d = length(p) + wobble;
        float alpha = smoothstep(0.95, 0.56, d);
        if (alpha < 0.01) discard;

        // Animated water drip ripples (frozen when uTime stops)
        float r1 = sin(length(p - vec2(0.18, -0.12)) * 28.0 - uTime * 4.2) * exp(-length(p - vec2(0.18, -0.12)) * 3.5);
        float r2 = sin(length(p + vec2(0.24, 0.16)) * 24.0 - uTime * 3.4) * exp(-length(p + vec2(0.24, 0.16)) * 3.8);
        vec2 ripple = vec2(r1 + r2, r1 - r2) * 0.008;

        vec2 rUv = (vReflCoord.xy / max(vReflCoord.w, 1e-4)) * 0.5 + 0.5;
        vec3 reflCol = texture2D(tReflection, clamp(rUv + ripple, 0.0, 1.0)).rgb;

        vec3 V = normalize(cameraPosition - vWs);
        float fresnel = mix(0.32, 0.94, pow(1.0 - max(V.y, 0.0), 3.0));
        vec3 col = mix(uTint * 0.22, reflCol * (uBlood > 0.5 ? vec3(1.0, 0.52, 0.48) : vec3(0.92, 0.98, 1.05)), fresnel);
        gl_FragColor = vec4(col, alpha * mix(0.72, 0.94, fresnel));
      }
    `,
  }))

  const waterPuddleMat = makePuddleMat('#16202a', false)
  const bloodPuddleMat = makePuddleMat('#3b0b08', true)
  const puddleSpecs = [
    {x: 1.85, z: 2.35, rx: 1.85, rz: 1.35, rot: 0.25, blood: false},   // Wide-view wet floor reflecting CRT + lamp!
    {x: -1.45, z: -0.95, rx: 1.55, rz: 1.20, rot: -0.4, blood: false}, // Center spine puddle reflecting Minotaur & bulb
    {x: 3.15, z: 5.15, rx: 1.75, rz: 1.15, rot: 0.12, blood: false},   // Under SE broken window
    {x: 2.65, z: -4.95, rx: 1.45, rz: 1.05, rot: -0.2, blood: false},  // Under NE broken window
    {x: 1.15, z: -1.65, rx: 0.95, rz: 0.72, rot: 0.65, blood: true},   // Glossy bloodstain (clear rainwater in KidMode)
  ]
  const puddleGeo = track(new THREE.CircleGeometry(1, 28))
  puddleGeo.rotateX(-Math.PI * 0.5)
  const bloodMeshes = []
  for (const ps of puddleSpecs) {
    const pm = new THREE.Mesh(puddleGeo, ps.blood ? bloodPuddleMat : waterPuddleMat)
    pm.position.set(ps.x, puddlePlaneY, ps.z)
    pm.scale.set(ps.rx, 1, ps.rz)
    pm.rotation.y = ps.rot
    puddleGroup.add(pm)
    if (ps.blood) bloodMeshes.push(pm)
  }

  function renderPlanarReflection(r, camera, hideObjects = []) {
    if (!planarEnabled || !r || !camera) return
    const sz = r.getDrawingBufferSize(new THREE.Vector2())
    const rw = Math.max(128, Math.round(sz.x * reflScale))
    const rh = Math.max(72, Math.round(sz.y * reflScale))
    if (reflRT.width !== rw || reflRT.height !== rh) reflRT.setSize(rw, rh)

    // Mirror camera across horizontal plane y = puddlePlaneY
    reflCam.fov = camera.fov
    reflCam.aspect = camera.aspect
    reflCam.near = camera.near
    reflCam.far = camera.far
    reflCam.position.copy(camera.position)
    reflCam.position.y = 2 * puddlePlaneY - camera.position.y
    const fwd = new THREE.Vector3()
    camera.getWorldDirection(fwd)
    const lookAtPt = camera.position.clone().addScaledVector(fwd, 10)
    lookAtPt.y = 2 * puddlePlaneY - lookAtPt.y
    reflCam.up.set(0, -1, 0)
    reflCam.lookAt(lookAtPt)
    reflCam.updateMatrixWorld()
    reflCam.updateProjectionMatrix()
    reflProjView.multiplyMatrices(reflCam.projectionMatrix, reflCam.matrixWorldInverse)

    const prevStates = hideObjects.map(o => o ? o.visible : false)
    hideObjects.forEach(o => { if (o) o.visible = false })
    puddleGroup.visible = false

    const prevRT = r.getRenderTarget()
    r.setRenderTarget(reflRT)
    r.clear()
    r.render(scene, reflCam)
    r.setRenderTarget(prevRT)

    puddleGroup.visible = planarEnabled
    hideObjects.forEach((o, i) => { if (o) o.visible = prevStates[i] })
  }

  // ==================================================================
  // Step 15: Pure GPU Particles (~5,500 particles, 5 Points draw calls)
  // ==================================================================
  const particlesGroup = new THREE.Group()
  particlesGroup.name = 'gpu-ambiance-particles'
  particlesGroup.visible = false
  scene.add(particlesGroup)

  const pCounts = lean
    ? {dust: 900, drips: 180, sparks: 140, ash: 380, rain: 700}
    : {dust: 2200, drips: 450, sparks: 350, ash: 900, rain: 1600}
  const particleMats = []

  const makeGpuPoints = (count, initFn, vertBody, fragBody, color, size, blending = THREE.AdditiveBlending) => {
    const pos = new Float32Array(count * 3)
    const seed = new Float32Array(count * 3)
    for (let i = 0; i < count; i++) initFn(i, pos, seed)
    const geo = track(new THREE.BufferGeometry())
    geo.setAttribute('position', new THREE.BufferAttribute(pos, 3))
    geo.setAttribute('aSeed', new THREE.BufferAttribute(seed, 3))
    const mat = track(new THREE.ShaderMaterial({
      uniforms: {uTime: {value: 0}, uColor: {value: new THREE.Color(color)}, uSize: {value: size}},
      transparent: true,
      depthWrite: false,
      blending,
      vertexShader: /* glsl */`
        attribute vec3 aSeed;
        uniform float uTime, uSize;
        varying float vAlpha;
        void main() {
          vec3 p = position;
          float a = 1.0;
          ${vertBody}
          vec4 mv = modelViewMatrix * vec4(p, 1.0);
          gl_PointSize = clamp(uSize * (12.0 / max(-mv.z, 0.6)), 1.0, 14.0);
          vAlpha = a;
          gl_Position = projectionMatrix * mv;
        }
      `,
      fragmentShader: /* glsl */`
        uniform vec3 uColor;
        varying float vAlpha;
        void main() {
          ${fragBody}
        }
      `,
    }))
    particleMats.push(mat)
    const pts = new THREE.Points(geo, mat)
    pts.frustumCulled = false
    particlesGroup.add(pts)
    return {pts, mat}
  }

  // 1. Floating dust motes (curl-like drift)
  makeGpuPoints(
    pCounts.dust,
    (i, pos, sd) => {
      pos[i * 3] = (rng() - 0.5) * 15.2
      pos[i * 3 + 1] = 0.25 + rng() * 2.95
      pos[i * 3 + 2] = (rng() - 0.5) * 13.2
      sd[i * 3] = rng() * TWO_PI; sd[i * 3 + 1] = 0.3 + rng() * 0.7; sd[i * 3 + 2] = rng()
    },
    `p.x += sin(uTime * 0.28 * aSeed.y + aSeed.x) * 0.35;
     p.y += sin(uTime * 0.22 * aSeed.y + aSeed.z * 6.28) * 0.24;
     p.z += cos(uTime * 0.25 * aSeed.y + aSeed.x * 1.3) * 0.35;
     a = 0.25 + 0.45 * aSeed.z;`,
    `float d = length(gl_PointCoord - 0.5); if (d > 0.5) discard;
     float s = smoothstep(0.5, 0.0, d); gl_FragColor = vec4(uColor * s * vAlpha, s * vAlpha);`,
    '#d8e4f2', 1.1
  )
  // 2. Dripping ceiling water droplets
  makeGpuPoints(
    pCounts.drips,
    (i, pos, sd) => {
      pos[i * 3] = (rng() - 0.5) * 14.0
      pos[i * 3 + 1] = 3.05
      pos[i * 3 + 2] = rng() < 0.5 ? -4.85 + (rng() - 0.5) * 0.6 : 2.15 + (rng() - 0.5) * 0.6
      sd[i * 3] = rng() * 4.0; sd[i * 3 + 1] = 0.6 + rng() * 0.8; sd[i * 3 + 2] = rng()
    },
    `float t = fract(uTime * 0.38 * aSeed.y + aSeed.x);
     p.y = max(0.03, 3.05 - t * t * 3.15);
     a = smoothstep(0.0, 0.1, t) * (1.0 - smoothstep(0.88, 1.0, t)) * 0.78;`,
    `vec2 q = gl_PointCoord - 0.5; q.x *= 2.0; float d = length(q); if (d > 0.5) discard;
     gl_FragColor = vec4(uColor * (1.0 - d * 2.0) * vAlpha, vAlpha);`,
    '#9cc8f5', 2.4
  )
  // 3. Ballistic sparks from breaker cabinet & furnace firebox
  makeGpuPoints(
    pCounts.sparks,
    (i, pos, sd) => {
      const fromFurn = i % 2 === 0
      pos[i * 3] = fromFurn ? 5.64 : -7.64
      pos[i * 3 + 1] = fromFurn ? 1.38 : 1.55
      pos[i * 3 + 2] = fromFurn ? -5.18 : -2.0
      sd[i * 3] = rng() * 3.0; sd[i * 3 + 1] = (rng() - 0.5) * 1.4; sd[i * 3 + 2] = (rng() - 0.5) * 1.4
    },
    `float t = fract(uTime * 0.9 + aSeed.x);
     p.x += (p.x > 0.0 ? -1.0 : 1.0) * t * (0.45 + abs(aSeed.y) * 0.65);
     p.z += aSeed.z * t * 0.9;
     p.y += t * 0.6 - t * t * 1.6;
     a = (1.0 - t) * step(0.08, t) * 0.95;`,
    `float d = length(gl_PointCoord - 0.5); if (d > 0.5) discard;
     float s = smoothstep(0.5, 0.05, d); gl_FragColor = vec4(uColor * 1.8 * s * vAlpha, s * vAlpha);`,
    '#ffb248', 2.6
  )
  // 4. Swirling paranormal ash / embers (soft teal starlight motes in KidMode)
  const ashEntry = makeGpuPoints(
    pCounts.ash,
    (i, pos, sd) => {
      pos[i * 3] = (rng() - 0.5) * 13.5
      pos[i * 3 + 1] = 0.2 + rng() * 2.6
      pos[i * 3 + 2] = (rng() - 0.5) * 11.5
      sd[i * 3] = rng() * TWO_PI; sd[i * 3 + 1] = 0.4 + rng() * 0.9; sd[i * 3 + 2] = rng()
    },
    `float ang = uTime * 0.22 * aSeed.y + aSeed.x;
     p.x += sin(ang) * 0.7;
     p.z += cos(ang * 0.85) * 0.7;
     p.y = 0.15 + fract((position.y + uTime * 0.11 * aSeed.y) / 2.8) * 2.8;
     a = 0.35 + 0.5 * aSeed.z;`,
    `float d = length(gl_PointCoord - 0.5); if (d > 0.5) discard;
     float s = smoothstep(0.5, 0.0, d); gl_FragColor = vec4(uColor * s * vAlpha, s * vAlpha);`,
    '#b8c2d2', 1.2
  )
  // 5. Exterior slanted rain sheets visible outside all 3 broken windows
  makeGpuPoints(
    pCounts.rain,
    (i, pos, sd) => {
      const wa = windowAnchors[i % Math.max(1, windowAnchors.length)] || {pos: [3.85, 2.64, 7.0], normal: [0, 0, -1], axis: 'x'}
      const along = (rng() - 0.5) * 4.5
      const out = 0.6 + rng() * 5.0
      pos[i * 3] = wa.pos[0] + (wa.axis === 'x' ? along : -wa.normal[0] * out)
      pos[i * 3 + 1] = 1.6 + rng() * 4.2
      pos[i * 3 + 2] = wa.pos[2] + (wa.axis === 'z' ? along : -wa.normal[2] * out)
      sd[i * 3] = rng() * 2.0; sd[i * 3 + 1] = 0.8 + rng() * 0.6; sd[i * 3 + 2] = rng()
    },
    `float t = fract(uTime * 1.9 * aSeed.y + aSeed.x);
     p.y -= t * 3.8;
     p.x -= t * 0.85;
     a = 0.55;`,
    `vec2 q = gl_PointCoord - 0.5; q.x *= 3.8; float d = length(q); if (d > 0.5) discard;
     gl_FragColor = vec4(uColor * (1.0 - d * 2.0) * vAlpha, vAlpha);`,
    '#b4d2f2', 3.4
  )
  const totalParticles = Object.values(pCounts).reduce((a, b) => a + b, 0)

  function syncState(state) {
    if (!state) return
    kidMode = Boolean(state.kidMode)
    skyMat.uniforms.uKidMode.value = kidMode ? 1.0 : 0.0
    ashEntry.mat.uniforms.uColor.value.set(kidMode ? '#a8f0ff' : '#c0c8d6')
    for (const bm of bloodMeshes) {
      bm.material = kidMode ? waterPuddleMat : bloodPuddleMat
    }
    for (const em of emergencyScatterLights) {
      em.light.intensity = scatteringEnabled ? (kidMode ? 0.35 : 1.1) : 0
    }
  }

  function update(dt, {frozen = false, bulbAngle = 0} = {}) {
    pendantShaft.rotation.z = bulbAngle
    if (frozen) return
    const step = Math.max(0, Math.min(0.05, Number.isFinite(dt) ? dt : 0))
    animAge += step

    if (scatteringEnabled) {
      for (const em of emergencyScatterLights) {
        // Gentle <= 1.2 Hz beacon swell
        const sw = 0.45 + 0.55 * (0.5 + 0.5 * Math.sin(animAge * 2.4 + em.phase))
        em.mat.uniforms.uPulse.value = kidMode ? 0.25 : sw
        em.light.intensity = (kidMode ? 0.35 : 1.1) * sw
      }
    }
    if (skyboxEnabled) {
      skyMat.uniforms.uTime.value = animAge
      // Distant storm sheet lightning (slow <= 0.5 Hz pulse, calm in KidMode)
      const cyc = Math.sin(animAge * 0.65) * Math.sin(animAge * 1.9 + 1.2)
      const flash = kidMode ? 0.0 : Math.max(0, cyc - 0.80) * 4.5
      skyMat.uniforms.uLightning.value = flash
    }
    if (shaftsEnabled) {
      for (const m of shaftMats) m.uniforms.uTime.value = animAge
    }
    if (planarEnabled) {
      waterPuddleMat.uniforms.uTime.value = animAge
      bloodPuddleMat.uniforms.uTime.value = animAge
    }
    if (particlesEnabled) {
      for (const m of particleMats) m.uniforms.uTime.value = animAge
    }
  }

  return {
    scatterGroup,
    skyGroup,
    shaftsGroup,
    puddleGroup,
    particlesGroup,
    setScatteringEnabled: on => {
      scatteringEnabled = Boolean(on)
      scatterGroup.visible = scatteringEnabled
      for (const em of emergencyScatterLights) em.light.intensity = scatteringEnabled ? (kidMode ? 0.35 : 1.1) : 0
    },
    setSkyboxEnabled: on => {
      skyboxEnabled = Boolean(on)
      skyGroup.visible = skyboxEnabled
      onSkyboxEnv?.(skyboxEnabled && skyboxEnvTarget ? skyboxEnvTarget.texture : null)
    },
    setShaftsEnabled: on => { shaftsEnabled = Boolean(on); shaftsGroup.visible = shaftsEnabled },
    setPlanarEnabled: on => { planarEnabled = Boolean(on); puddleGroup.visible = planarEnabled },
    setParticlesEnabled: on => { particlesEnabled = Boolean(on); particlesGroup.visible = particlesEnabled },
    renderPlanarReflection,
    syncState,
    update,
    getStats: () => ({
      scatteringEnabled,
      skyboxEnabled,
      shaftsEnabled,
      planarEnabled,
      particlesEnabled,
      totalParticles,
      puddleCount: puddleSpecs.length,
    }),
    dispose() {
      onSkyboxEnv?.(null)
      scatterGroup.removeFromParent()
      skyGroup.removeFromParent()
      shaftsGroup.removeFromParent()
      puddleGroup.removeFromParent()
      particlesGroup.removeFromParent()
      for (const d of disposables) {
        try { d.dispose?.() } catch { /* ignore */ }
      }
      disposables.length = 0
    },
  }
}
