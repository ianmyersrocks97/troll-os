// Cybernetic-Steampunk World Tree visual architecture:
// 1) Rotating cosmic starry sky with swirling nebula bands and distant spiral galaxies
// 2) Half-organic (twisting gnarled wood + violet veins) / half-cybernetic-steampunk (riveted armor, brass pipes, arc reactor, antenna spires)
// 3) Open circular computer motherboard reactor ring + blazing plasma core + massive roots & armored cables plunging past the bottom of the screen
// 4) Interactive "Fun Realm / Sandbox" stargate portal in the open central heart of the trunk

import {NOISE} from '../../../scaffold/interface/genesis/arena/noise.mjs'
import {tagAsciiMaterial} from '../../../scaffold/interface/genesis/arena/realm-ascii-shader.mjs'

export const SANDBOX_PORTAL_POS = Object.freeze([0, 4.3, 2.85])
export const SANDBOX_PORTAL_RADIUS = 2.15

const V = (THREE, x, y, z) => new THREE.Vector3(x, y, z)

/** Tapered organic or armored tube limb along a CatmullRomCurve3. */
export function buildLimbGeo(THREE, path, r0, r1, rough, segments = 24, sides = 10) {
  const g = new THREE.TubeGeometry(path, segments, 1, sides, false)
  const p = g.attributes.position, c = new THREE.Vector3(), v = new THREE.Vector3()
  for (let i = 0; i <= segments; i++) {
    path.getPointAt(i / segments, c)
    const r = r0 + (r1 - r0) * Math.pow(i / segments, 0.8)
    for (let j = 0; j <= sides; j++) {
      const n = i * (sides + 1) + j
      v.fromBufferAttribute(p, n).sub(c)
      const a = (j / sides) * Math.PI * 2
      const bump = rough > 0 ? rough * (Math.sin(a * 3 + i * 0.35) * 0.5 + Math.sin(a * 7 - i * 0.6) * 0.3) : 0
      v.multiplyScalar(r * (1 + bump)).add(c)
      p.setXYZ(n, v.x, v.y, v.z)
    }
  }
  g.computeVertexNormals()
  return g
}

/**
 * Replaces the World Tree sky dome shader with a deep rotating starry cosmos
 * featuring swirling multi-band nebula clouds, distant spiral galaxies, twinkling starfields,
 * and a 3D parallax rotating star particle shell. Preserves all existing skyUniforms.
 */
export function upgradeTreeSkyToCosmos({THREE, place, uCalm, lean = false}) {
  const sky = place.sky
  const uRot = {value: 0}
  const uTheme = {value: 0} // 0 = Arcane cosmic indigo/violet/cyan, 1 = Steampunk brass/amber/cosmos
  const uniforms = {
    ...sky.material.uniforms,
    uRot,
    uTheme,
    uCalm,
  }
  const oldMat = sky.material
  sky.material = new THREE.ShaderMaterial({
    side: THREE.BackSide,
    depthWrite: false,
    fog: false,
    uniforms,
    vertexShader: `
      varying vec3 vDir;
      void main(){
        vDir = normalize(position);
        vec4 p = projectionMatrix * mat4(mat3(modelViewMatrix)) * vec4(position, 1.0);
        gl_Position = p.xyww;
      }
    `,
    fragmentShader: NOISE + `
      varying vec3 vDir;
      uniform vec3 zenith, high, low, glow, uDomainColor;
      uniform float uTime, uDomain, uRot, uTheme, uCalm;

      mat2 rot2(float a) { float c = cos(a), s = sin(a); return mat2(c, -s, s, c); }

      float starLayer(vec3 p, float scale, float threshold, float t) {
        vec3 q = p * scale;
        vec3 id = floor(q);
        vec3 f = fract(q) - 0.5;
        float r1 = h21(id.xy + id.z * 37.3);
        float r2 = h21(id.yz * 19.1 + id.x * 7.7);
        float r3 = h21(id.zx * 23.7 + id.y * 11.3);
        vec3 off = (vec3(r1, r2, r3) - 0.5) * 0.62;
        float d = length(f - off);
        float exist = smoothstep(threshold, 1.0, r1);
        float core = exp(-d * d * 88.0);
        float flare = exp(-abs(f.x - off.x) * 32.0) * exp(-abs(f.y - off.y) * 5.0) * 0.28 * step(0.955, r1);
        float tw = 0.68 + 0.32 * sin(t * (1.8 + r2 * 4.5) + r3 * 62.83);
        return (core + flare) * exist * tw;
      }

      vec3 spiralGalaxy(vec3 dir, vec3 center, vec3 axisA, vec3 axisB, float radius, float tilt, vec3 coreCol, vec3 armCol) {
        vec3 nCenter = normalize(center);
        float facing = dot(dir, nCenter);
        if (facing < 0.72) return vec3(0.0);
        vec3 diff = dir - nCenter * facing;
        vec2 uv = vec2(dot(diff, axisA), dot(diff, axisB)) / radius;
        uv.y *= tilt;
        float r = length(uv);
        if (r > 1.5) return vec3(0.0);
        float ang = atan(uv.y, uv.x);
        float spiral = 0.5 + 0.5 * sin(ang * 2.0 - r * 7.8 + fbm(uv * 3.0) * 1.4);
        float disc = exp(-r * 2.4) * (0.45 + 0.75 * spiral);
        float bulge = exp(-r * r * 18.0);
        return armCol * disc * 0.92 + coreCol * bulge * 1.65;
      }

      void main() {
        vec3 n = normalize(vDir);
        // Slow majestic galactic rotation around a tilted cosmic axis
        vec3 rn = n;
        rn.xz = rot2(uRot) * rn.xz;
        rn.xy = rot2(uRot * 0.28 + 0.24) * rn.xy;

        // Deep cosmic space base (crisp dark navy/black so stars, spiral galaxies, and the cyber tree pop)
        vec3 spaceZenith = mix(vec3(0.010, 0.014, 0.044), vec3(0.022, 0.015, 0.012), uTheme);
        vec3 spaceMid    = mix(vec3(0.024, 0.022, 0.072), vec3(0.052, 0.032, 0.024), uTheme);
        vec3 col = mix(spaceZenith, spaceMid, smoothstep(-0.45, 0.55, rn.y));

        // Swirling galactic Milky Way & colorful nebula wisps matching cosmic reference
        vec2 sp = vec2(atan(rn.z, rn.x) * 1.6, rn.y * 3.1);
        float band = exp(-pow(rn.y * 2.2 - 0.12 * sin(sp.x * 1.4), 2.0));
        float n1 = fbm(sp * 1.35 + vec2(uTime * 0.005, -uTime * 0.003));
        float n2 = fbm(sp * 2.8 - vec2(uTime * 0.007, uTime * 0.004) + n1 * 1.45);
        float neb = smoothstep(0.32, 0.84, n1 * 0.58 + n2 * 0.42) * (0.42 + 0.78 * band);

        vec3 nebA = mix(vec3(0.56, 0.20, 0.72), vec3(0.70, 0.38, 0.16), uTheme);
        vec3 nebB = mix(vec3(0.12, 0.52, 0.82), vec3(0.38, 0.24, 0.58), uTheme);
        vec3 nebC = mix(vec3(0.95, 0.58, 0.34), vec3(0.96, 0.72, 0.36), uTheme);
        col += nebA * neb * 0.46;
        col += nebB * smoothstep(0.42, 0.84, n2) * (0.28 + 0.56 * band) * 0.44;
        col += nebC * pow(max(0.0, n1 * n2), 1.9) * band * 0.52;

        // Three distant procedural spiral galaxies rotating slowly with the sky
        col += spiralGalaxy(rn, vec3(-0.62, -0.02, -0.78), normalize(vec3(0.78, 0.12, -0.61)), normalize(vec3(0.08, 0.99, 0.10)), 0.19, 2.3, vec3(1.0, 0.88, 0.74), vec3(0.68, 0.48, 0.98));
        col += spiralGalaxy(rn, vec3(0.66, -0.14, -0.74), normalize(vec3(0.74, -0.15, 0.65)), normalize(vec3(0.15, 0.98, 0.06)), 0.17, 2.5, vec3(0.98, 0.92, 0.78), vec3(0.42, 0.78, 1.0));
        col += spiralGalaxy(rn, vec3(-0.34, 0.42, -0.84), normalize(vec3(0.92, 0.16, -0.35)), normalize(vec3(-0.14, 0.98, 0.11)), 0.15, 2.0, vec3(1.0, 0.78, 0.92), vec3(0.82, 0.42, 0.88));

        // 3-tier crisp twinkling starfield visible in both ASCII Symbols and Engraved modes
        float s1 = starLayer(rn, 26.0, 0.90, uTime);
        float s2 = starLayer(rn + vec3(3.1, 1.7, 5.2), 54.0, 0.89, uTime * 1.2);
        float s3 = starLayer(rn + vec3(7.4, 2.9, 1.3), 102.0, 0.86, uTime * 0.9);
        vec3 starTint = mix(vec3(0.74, 0.92, 1.0), vec3(1.0, 0.90, 0.72), fract(n2 * 7.3));
        col += starTint * s1 * 2.15 + vec3(0.90, 0.95, 1.0) * s2 * 1.25 + vec3(0.72, 0.82, 1.0) * s3 * 0.68;

        // Subtle domain expansion tint
        col = mix(col, mix(col, uDomainColor * 0.35, 0.55), uDomain * 0.5);
        gl_FragColor = vec4(col, 0.48);
      }
    `,
  })
  oldMat?.dispose?.()

  // 3D Parallax Rotating Starfield Shell around the World Tree
  const starCount = lean ? 440 : 1200
  const starPos = new Float32Array(starCount * 3)
  const starCol = new Float32Array(starCount * 3)
  let seed = 1337
  const rand = () => (seed = (seed * 16807) % 2147483647) / 2147483647
  const palette = [
    new THREE.Color('#ffffff'),
    new THREE.Color('#96ebff'),
    new THREE.Color('#ffe0a8'),
    new THREE.Color('#e0a6ff'),
    new THREE.Color('#84d8ff'),
  ]
  for (let i = 0; i < starCount; i++) {
    const theta = rand() * Math.PI * 2
    const phi = Math.acos(2 * rand() - 1)
    const r = 64 + rand() * 140
    starPos[i * 3] = Math.sin(phi) * Math.cos(theta) * r
    starPos[i * 3 + 1] = Math.cos(phi) * r + 8.0
    starPos[i * 3 + 2] = Math.sin(phi) * Math.sin(theta) * r
    const c = palette[Math.floor(rand() * palette.length)]
    const b = 0.72 + rand() * 0.28
    starCol[i * 3] = c.r * b
    starCol[i * 3 + 1] = c.g * b
    starCol[i * 3 + 2] = c.b * b
  }
  const starGeo = new THREE.BufferGeometry()
  starGeo.setAttribute('position', new THREE.BufferAttribute(starPos, 3))
  starGeo.setAttribute('color', new THREE.BufferAttribute(starCol, 3))
  const starMat = new THREE.PointsMaterial({
    size: lean ? 1.85 : 2.15,
    sizeAttenuation: true,
    vertexColors: true,
    transparent: true,
    opacity: 0.94,
    depthWrite: false,
    blending: THREE.AdditiveBlending,
    fog: false,
  })
  const starField = new THREE.Points(starGeo, starMat)
  starField.name = 'rotating-starfield'
  starField.frustumCulled = false
  place.scene.add(starField)

  return {
    starField,
    setTheme(themeId) {
      uTheme.value = themeId === 'steampunk' ? 1 : 0
    },
    update(dt, frozen) {
      if (!frozen) {
        uRot.value += dt * 0.045
        starField.rotation.y += dt * 0.026
        starField.rotation.z = Math.sin(uRot.value * 0.4) * 0.075
      }
    },
    dispose() {
      starField.removeFromParent()
      starGeo.dispose()
      starMat.dispose()
    },
  }
}

/**
 * Builds the cybernetic-steampunk World Tree architecture:
 *  - Left trunk: gnarled sculptural organic bark ribs + glowing amethyst arcane energy veins
 *  - Right trunk & branches: riveted steel & dark-plate armor shells, brass pipes, spinning arc-reactor chest core, antenna spires
 *  - Below trunk: open circular computer motherboard reactor ring tilted toward the viewer, blazing central plasma core with rising lightning arcs,
 *    and 16 massive roots (8 organic left + 8 armored cyber-cables right) curving over the motherboard and plunging past the bottom of the screen (y = -24.5)
 *  - Center open trunk (no branches, y = 4.3): interactive steampunk-cybernetic Fun Realm / Sandbox stargate portal
 */
export function buildCyberTreeArchitecture({THREE, scene, mats, zones, uTime, lean = false}) {
const V = (x, y, z) => new THREE.Vector3(x, y, z)
  const group = new THREE.Group()
  group.name = 'cyber-tree-architecture'
  scene.add(group)

  const geos = []
  const ownMats = []
  const trackG = g => { geos.push(g); return g }
  const trackM = m => { ownMats.push(m); return m }

  const steelMat = trackM(tagAsciiMaterial(new THREE.MeshStandardMaterial({
    color: '#8da2ba', metalness: 0.44, roughness: 0.34, emissive: '#304052', emissiveIntensity: 0.34,
  }), 'metal'))
  const darkPlateMat = trackM(tagAsciiMaterial(new THREE.MeshStandardMaterial({
    color: '#5d7086', metalness: 0.42, roughness: 0.38, emissive: '#202c3a', emissiveIntensity: 0.32,
  }), 'metal'))
  const copperMat = trackM(tagAsciiMaterial(new THREE.MeshStandardMaterial({
    color: '#d47c42', metalness: 0.46, roughness: 0.30, emissive: '#4d2810', emissiveIntensity: 0.34,
  }), 'metal'))
  const brassGearMat = trackM(tagAsciiMaterial(new THREE.MeshStandardMaterial({
    color: '#e5b658', metalness: 0.48, roughness: 0.26, emissive: '#543c14', emissiveIntensity: 0.34,
  }), 'metal'))
  const organicRootMat = trackM(tagAsciiMaterial(new THREE.MeshStandardMaterial({
    color: '#88542e', roughness: 0.80, metalness: 0.06, emissive: '#301a0c', emissiveIntensity: 0.30,
  }), 'stone'))
  const cyanGlowMat = trackM(tagAsciiMaterial(new THREE.MeshStandardMaterial({
    color: '#5cf4ff', emissive: '#22e2ff', emissiveIntensity: 1.65, roughness: 0.16, metalness: 0.18,
  }), 'metal'))
  const violetGlowMat = trackM(tagAsciiMaterial(new THREE.MeshStandardMaterial({
    color: '#ba7eff', emissive: '#8f44ff', emissiveIntensity: 1.45, roughness: 0.20, metalness: 0.14,
  }), 'stone'))
  const amberGlowMat = trackM(tagAsciiMaterial(new THREE.MeshStandardMaterial({
    color: '#ffc668', emissive: '#ff9628', emissiveIntensity: 1.50, roughness: 0.22, metalness: 0.2,
  }), 'metal'))

  // Soft front-quarter fill & rim lights (regular warm wood fill on left + crisp steel/brass rim on right, no extra neon)
  const woodFillLight = new THREE.DirectionalLight('#ffdcb4', 0.78)
  woodFillLight.position.set(-22, 16, 26)
  group.add(woodFillLight)

  const metalRimLight = new THREE.DirectionalLight('#cce2ff', 0.88)
  metalRimLight.position.set(24, 18, 22)
  group.add(metalRimLight)

  // =========================================================================
  // 1) HALF-ORGANIC LEFT BARK RIBS + HALF-CYBERNETIC-STEAMPUNK RIGHT CHASSIS
  // =========================================================================
  const trunkArmor = new THREE.Group()
  trunkArmor.name = 'cyber-trunk-chassis'
  group.add(trunkArmor)

  // Left side: 5 sculptural gnarled living-wood trunk ribs + glowing violet energy veins (matching left side of reference)
  const leftRibDefs = [
    [V(-2.7, -3.5, 0.9), V(-2.4, 2.2, 1.35), V(-2.0, 8.2, 1.15), V(-1.7, 14.5, 0.9), V(-2.1, 19.8, 0.1)],
    [V(-1.9, -4.0, 1.3), V(-1.85, 1.6, 1.65), V(-1.45, 7.6, 1.42), V(-1.35, 13.8, 1.25), V(-1.2, 19.2, 0.45)],
    [V(-3.1, -2.5, 0.1), V(-2.6, 3.8, 0.5), V(-2.3, 10.6, 0.65), V(-2.4, 17.2, 0.2)],
    [V(-1.2, 6.8, 1.5), V(-1.55, 11.4, 1.55), V(-1.1, 16.4, 1.32), V(-1.6, 20.5, 0.4)],
  ]
  for (let i = 0; i < leftRibDefs.length; i++) {
    const curve = new THREE.CatmullRomCurve3(leftRibDefs[i])
    trunkArmor.add(new THREE.Mesh(trackG(buildLimbGeo(THREE, curve, 0.48 - i * 0.05, 0.24, 0.24, 22, 8)), organicRootMat))
    // Glowing amethyst energy nodules tucked along the organic gnarled grooves
    for (const t of [0.22, 0.48, 0.72]) {
      const pt = curve.getPointAt(t)
      const vein = new THREE.Mesh(trackG(new THREE.SphereGeometry(0.18, 7, 5)), violetGlowMat)
      vein.position.set(pt.x + 0.08, pt.y, pt.z + 0.24)
      vein.scale.set(0.75, 1.85, 0.55)
      trunkArmor.add(vein)
    }
  }

  // Right side: tiered curved steel & dark-plate armor shells wrapping right flank (y = 0.2 .. 19.6)
  const plateTiers = [
    {y: 1.2, h: 3.1, r: 2.92, a0: -0.32, aLen: 2.15, mat: darkPlateMat},
    {y: 4.5, h: 3.0, r: 2.66, a0: -0.26, aLen: 2.08, mat: steelMat},
    {y: 7.8, h: 3.0, r: 2.48, a0: -0.22, aLen: 2.02, mat: darkPlateMat},
    {y: 11.1, h: 3.0, r: 2.34, a0: -0.24, aLen: 1.98, mat: steelMat},
    {y: 14.3, h: 3.0, r: 2.16, a0: -0.20, aLen: 1.94, mat: darkPlateMat},
    {y: 17.4, h: 2.8, r: 1.88, a0: -0.18, aLen: 1.88, mat: steelMat},
  ]
  for (let i = 0; i < plateTiers.length; i++) {
    const pt = plateTiers[i]
    const shell = new THREE.Mesh(
      trackG(new THREE.CylinderGeometry(pt.r * 0.94, pt.r, pt.h, lean ? 10 : 18, 1, true, pt.a0, pt.aLen)),
      pt.mat,
    )
    shell.position.set(0.26, pt.y, -0.16)
    trunkArmor.add(shell)

    // Steampunk brass seam clamp & rivets binding cyber armor to organic wood along front seam
    const clamp = new THREE.Mesh(trackG(new THREE.BoxGeometry(0.95, 0.24, 0.28)), brassGearMat)
    clamp.position.set(0.76, pt.y + 0.15, pt.r * 0.86)
    clamp.rotation.y = 0.24
    trunkArmor.add(clamp)

    const bolt = new THREE.Mesh(trackG(new THREE.CylinderGeometry(0.11, 0.11, 0.14, 8).rotateX(Math.PI / 2)), copperMat)
    bolt.position.set(0.45, pt.y + 0.15, pt.r * 0.92)
    trunkArmor.add(bolt)

    // Glowing cyan/amber circuit band inset along right cybernetic chassis
    const circuit = new THREE.Mesh(
      trackG(new THREE.TorusGeometry(pt.r * 0.99, 0.068, 5, 22, 1.75)),
      i % 2 === 0 ? cyanGlowMat : amberGlowMat,
    )
    circuit.position.set(0.28, pt.y - 0.55, -0.14)
    circuit.rotation.set(Math.PI / 2, 0, pt.a0 + 0.1)
    trunkArmor.add(circuit)
  }

  // Prominent Arc-Reactor / Steampunk Boiler Core on the upper-right chest (matching 10075.jpg)
  const chestCore = new THREE.Group()
  chestCore.position.set(1.92, 13.8, 1.32)
  chestCore.rotation.y = 0.36
  trunkArmor.add(chestCore)
  chestCore.add(new THREE.Mesh(trackG(new THREE.CylinderGeometry(1.18, 1.32, 0.52, 20).rotateX(Math.PI / 2)), darkPlateMat))
  chestCore.add(new THREE.Mesh(trackG(new THREE.TorusGeometry(1.06, 0.14, 7, 24)), brassGearMat))
  chestCore.add(new THREE.Mesh(trackG(new THREE.TorusGeometry(0.72, 0.11, 6, 20)), cyanGlowMat))
  chestCore.add(new THREE.Mesh(trackG(new THREE.SphereGeometry(0.50, 14, 10)), cyanGlowMat))

  // Secondary lower-right steampunk pressure dial / turbine node (y = 7.4)
  const lowerNode = new THREE.Group()
  lowerNode.position.set(2.15, 7.6, 1.48)
  lowerNode.rotation.y = 0.42
  trunkArmor.add(lowerNode)
  lowerNode.add(new THREE.Mesh(trackG(new THREE.CylinderGeometry(0.76, 0.86, 0.42, 16).rotateX(Math.PI / 2)), steelMat))
  lowerNode.add(new THREE.Mesh(trackG(new THREE.TorusGeometry(0.68, 0.11, 6, 20)), copperMat))
  lowerNode.add(new THREE.Mesh(trackG(new THREE.SphereGeometry(0.34, 10, 8)), amberGlowMat))

  // Rotating brass gear rings mounted on the right cybernetic chassis
  const chestGear = new THREE.Group()
  chestGear.position.set(0, 0, 0.30)
  for (let i = 0; i < 12; i++) {
    const a = (i / 12) * Math.PI * 2
    const tooth = new THREE.Mesh(trackG(new THREE.BoxGeometry(0.18, 0.30, 0.16)), copperMat)
    tooth.position.set(Math.cos(a) * 1.18, Math.sin(a) * 1.18, 0)
    tooth.rotation.z = a
    chestGear.add(tooth)
  }
  chestCore.add(chestGear)

  // Vertical steampunk copper & steel conduit pipes running up the right side of the trunk
  const pipeOffsets = [
    {x: 2.38, z: 1.05, r: 0.22, y0: -5.5, y1: 18.8, mat: copperMat},
    {x: 2.86, z: 0.45, r: 0.18, y0: -6.2, y1: 17.6, mat: steelMat},
    {x: 1.62, z: 1.72, r: 0.15, y0: -5.0, y1: 12.6, mat: brassGearMat},
    {x: 2.15, z: -0.75, r: 0.20, y0: -5.8, y1: 19.5, mat: copperMat},
  ]
  for (const po of pipeOffsets) {
    const curve = new THREE.CatmullRomCurve3([
      V(po.x * 1.18, po.y0, po.z + 0.55),
      V(po.x * 1.06, (po.y0 + po.y1) * 0.22, po.z + 0.28),
      V(po.x * 0.96, (po.y0 + po.y1) * 0.58, po.z + 0.08),
      V(po.x * 0.78, po.y1, po.z - 0.18),
    ])
    trunkArmor.add(new THREE.Mesh(trackG(new THREE.TubeGeometry(curve, 22, po.r, 8, false)), po.mat))
    for (let k = 0; k < 5; k++) {
      const pt = curve.getPointAt(0.14 + k * 0.19)
      const ring = new THREE.Mesh(trackG(new THREE.TorusGeometry(po.r * 1.38, 0.055, 5, 12).rotateX(Math.PI / 2)), brassGearMat)
      ring.position.copy(pt)
      trunkArmor.add(ring)
    }
  }

  // Cybernetic armored branch sleeves, glowing joint rings & vertical steampunk antenna spires on right-side branches
  for (const z of zones) {
    if (z.stratum < 1 || z.pos[0] <= 1.5) continue
    const from = V(1.6, z.pos[1] - 2.2, -0.25)
    const mid = V(z.pos[0] * 0.52, z.pos[1] - 1.0, z.pos[2] * 0.52)
    const to = V(z.pos[0] * 0.88, z.pos[1] - 0.22, z.pos[2] - 0.18)
    const bCurve = new THREE.CatmullRomCurve3([from, mid, to])
    trunkArmor.add(new THREE.Mesh(trackG(buildLimbGeo(THREE, bCurve, 0.96, 0.36, 0, 14, 8)), steelMat))
    for (const frac of [0.24, 0.52, 0.78]) {
      const p = bCurve.getPointAt(frac)
      const tan = bCurve.getTangentAt(frac)
      const joint = new THREE.Mesh(trackG(new THREE.TorusGeometry(0.66 - frac * 0.26, 0.075, 6, 16)), frac === 0.52 ? cyanGlowMat : brassGearMat)
      joint.position.copy(p)
      joint.quaternion.setFromUnitVectors(V(0, 0, 1), tan)
      trunkArmor.add(joint)
    }
    if (z.stratum >= 2) {
      const spire = new THREE.Group()
      spire.position.set(z.pos[0] * 1.12, z.pos[1] + 0.65, z.pos[2] - 1.2)
      spire.add(new THREE.Mesh(trackG(new THREE.CylinderGeometry(0.05, 0.18, 3.6, 6)), steelMat))
      const tip = new THREE.Mesh(trackG(new THREE.OctahedronGeometry(0.24, 0)), cyanGlowMat)
      tip.position.y = 1.95
      spire.add(tip)
      for (const dy of [0.55, 1.15]) {
        const disc = new THREE.Mesh(trackG(new THREE.TorusGeometry(0.36 - dy * 0.12, 0.04, 5, 12).rotateX(Math.PI / 2)), copperMat)
        disc.position.y = dy
        spire.add(disc)
      }
      trunkArmor.add(spire)
    }
  }

  // =========================================================================
  // 2) OPEN COMPUTER MOTHERBOARD RING + BLAZING PLASMA CORE + DEEP ROOTS
  //    EXTENDING BELOW THE SCREEN (y = -24.5)
  // =========================================================================
  const rootCore = new THREE.Group()
  rootCore.name = 'computer-root-core'
  group.add(rootCore)

  // Open circular motherboard / reactor ring tilted slightly forward so the ring & glowing plasma well shine cleanly without hiding lower cables
  const ringY = -7.0
  const ringGroup = new THREE.Group()
  ringGroup.position.set(0, ringY, 0.6)
  ringGroup.rotation.x = 0.22
  rootCore.add(ringGroup)

  // Outer notched cyber-steel motherboard torus + mid brass track + inner plasma collar (open center so space & cables pass right through!)
  ringGroup.add(new THREE.Mesh(trackG(new THREE.TorusGeometry(15.0, 0.72, 10, 48).rotateX(Math.PI / 2)), darkPlateMat))
  ringGroup.add(new THREE.Mesh(trackG(new THREE.TorusGeometry(13.2, 0.26, 8, 44).rotateX(Math.PI / 2)), steelMat))
  ringGroup.add(new THREE.Mesh(trackG(new THREE.TorusGeometry(10.6, 0.34, 8, 40).rotateX(Math.PI / 2)), copperMat))
  ringGroup.add(new THREE.Mesh(trackG(new THREE.TorusGeometry(5.6, 0.38, 8, 32).rotateX(Math.PI / 2)), steelMat))

  const rotatingRing = new THREE.Mesh(trackG(new THREE.TorusGeometry(8.2, 0.16, 6, 36).rotateX(Math.PI / 2)), brassGearMat)
  rotatingRing.position.y = 0.22
  ringGroup.add(rotatingRing)

  const cyanRingTrack = new THREE.Mesh(trackG(new THREE.TorusGeometry(12.2, 0.11, 6, 44).rotateX(Math.PI / 2)), cyanGlowMat)
  cyanRingTrack.position.y = 0.24
  ringGroup.add(cyanRingTrack)

  // 16 Radial motherboard bus spokes, armored server blocks & glowing circuit LED traces
  for (let i = 0; i < 16; i++) {
    const a = (i / 16) * Math.PI * 2
    const spoke = new THREE.Mesh(trackG(new THREE.BoxGeometry(0.74, 0.42, 9.6)), i % 2 === 0 ? steelMat : darkPlateMat)
    spoke.position.set(Math.sin(a) * 10.3, 0.05, Math.cos(a) * 10.3)
    spoke.rotation.y = a
    ringGroup.add(spoke)

    const led = new THREE.Mesh(trackG(new THREE.BoxGeometry(0.22, 0.12, 3.8)), i % 3 === 0 ? amberGlowMat : cyanGlowMat)
    led.position.set(Math.sin(a) * 12.0, 0.30, Math.cos(a) * 12.0)
    led.rotation.y = a
    ringGroup.add(led)
  }

  // Blazing central plasma core well directly beneath the trunk roots
  const plasmaCore = new THREE.Mesh(trackG(new THREE.CircleGeometry(5.2, 32).rotateX(-Math.PI / 2)), cyanGlowMat)
  plasmaCore.position.y = 0.06
  ringGroup.add(plasmaCore)

  const plasmaHalo = new THREE.Mesh(trackG(new THREE.TorusGeometry(5.3, 0.24, 8, 32).rotateX(Math.PI / 2)), violetGlowMat)
  plasmaHalo.position.y = 0.26
  ringGroup.add(plasmaHalo)

  // 8 Rising cyan & violet lightning / plasma arcs surging from the computer core up into the roots
  const plasmaArcs = []
  for (let i = 0; i < 8; i++) {
    const a = (i / 8) * Math.PI * 2 + 0.25
    const rBase = 1.1 + (i % 3) * 1.1
    const arcPts = [
      V(Math.cos(a) * rBase, ringY + 0.2, Math.sin(a) * rBase * 0.75 + 0.6),
      V(Math.cos(a + 0.35) * (rBase + 0.7), ringY + 2.1, Math.sin(a + 0.35) * rBase * 0.75 + 0.9),
      V(Math.cos(a - 0.25) * (rBase * 0.65), ringY + 4.3, Math.sin(a - 0.25) * rBase * 0.55 + 0.4),
      V(Math.cos(a) * 0.7, ringY + 6.4, Math.sin(a) * 0.5),
    ]
    const arc = new THREE.Mesh(
      trackG(new THREE.TubeGeometry(new THREE.CatmullRomCurve3(arcPts), 16, 0.11, 5, false)),
      i % 2 === 0 ? cyanGlowMat : violetGlowMat,
    )
    rootCore.add(arc)
    plasmaArcs.push(arc)
  }

  // 16 MASSIVE ROOTS & ARMORED CYBER-CABLES curving OVER the front of the motherboard ring
  // and plunging straight down PAST the bottom of the screen (to y = -24.5) like computer power cords!
  for (let i = 0; i < 16; i++) {
    const isCyber = i >= 8
    const idx = isCyber ? i - 8 : i
    const frac = idx / 7 // 0 .. 1 from near-center to wide flank
    const side = isCyber ? 1 : -1
    const xStart = side * (0.9 + frac * 1.8)
    const xSpread = side * (2.6 + frac * 11.8)
    const zFront = 1.6 + Math.sin(frac * Math.PI) * 5.2 + (idx % 2) * 1.6
    const path = new THREE.CatmullRomCurve3([
      V(xStart, -1.6 - (idx % 2) * 0.5, 0.5 + (idx % 3) * 0.25),
      V(xSpread * 0.54, -4.4 - (idx % 2) * 0.6, zFront * 0.65),
      V(xSpread * 0.92, -6.9 - (idx % 2) * 0.4, zFront + 1.8),
      V(xSpread * 1.14, -12.6 - (idx % 3) * 1.2, zFront + 3.4),
      V(xSpread * 1.28, -24.5, zFront + 4.2),
    ])
    const r0 = isCyber ? 0.64 : 0.76
    const r1 = isCyber ? 0.34 : 0.28
    const rootMesh = new THREE.Mesh(
      trackG(buildLimbGeo(THREE, path, r0, r1, isCyber ? 0.02 : 0.22, 26, 8)),
      isCyber ? (idx % 2 === 0 ? steelMat : darkPlateMat) : organicRootMat,
    )
    rootCore.add(rootMesh)

    // Ribbed copper clamps & glowing cyan power segments along the descending right cyber-cables (matching 10075.jpg!)
    if (isCyber) {
      for (const t of [0.22, 0.44, 0.64, 0.80]) {
        const pt = path.getPointAt(t)
        const tan = path.getTangentAt(t)
        const collar = new THREE.Mesh(
          trackG(new THREE.CylinderGeometry(0.54 - t * 0.16, 0.54 - t * 0.16, t === 0.64 ? 1.55 : 0.44, 10)),
          t === 0.64 ? cyanGlowMat : (t === 0.44 ? copperMat : brassGearMat),
        )
        collar.position.copy(pt)
        collar.quaternion.setFromUnitVectors(V(0, 1, 0), tan)
        rootCore.add(collar)
      }
    } else {
      // Glowing violet arcane sap veins along the descending left organic roots
      for (const t of [0.32, 0.58]) {
        const pt = path.getPointAt(t)
        const node = new THREE.Mesh(trackG(new THREE.SphereGeometry(0.24, 7, 5)), violetGlowMat)
        node.position.set(pt.x, pt.y + 0.18, pt.z + 0.34)
        node.scale.set(0.85, 1.6, 0.6)
        rootCore.add(node)
      }
    }
  }

  // =========================================================================
  // 3) CENTRAL "FUN REALM / SANDBOX" STARGATE PORTAL (middle branch-free trunk)
  // =========================================================================
  const portalGroup = new THREE.Group()
  portalGroup.name = 'sandbox-fun-realm-portal'
  portalGroup.position.set(...SANDBOX_PORTAL_POS)
  group.add(portalGroup)

  const uPortalHover = {value: 0}
  const uPortalTheme = {value: 0}
  const portalMat = trackM(new THREE.ShaderMaterial({
    transparent: true,
    depthWrite: false,
    side: THREE.DoubleSide,
    uniforms: {uTime, uHover: uPortalHover, uTheme: uPortalTheme},
    vertexShader: `varying vec2 vUv; void main(){ vUv = uv * 2.0 - 1.0; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }`,
    fragmentShader: NOISE + `
      varying vec2 vUv;
      uniform float uTime, uHover, uTheme;
      void main() {
        float r = length(vUv);
        if (r > 1.0) discard;
        float ang = atan(vUv.y, vUv.x);
        float swirl = fbm(vec2(ang * 2.2 + uTime * (1.2 + uHover * 0.9) - r * 4.5, r * 4.0 - uTime * 0.8));
        float rings = 0.5 + 0.5 * sin(r * 18.0 - uTime * 3.6 + swirl * 3.0);
        vec3 innerA = mix(vec3(0.18, 0.88, 1.0), vec3(1.0, 0.78, 0.32), uTheme);
        vec3 outerB = mix(vec3(0.46, 0.18, 0.92), vec3(0.72, 0.32, 0.14), uTheme);
        vec3 col = mix(innerA, outerB, smoothstep(0.12, 0.92, r));
        col += vec3(0.88, 0.98, 1.0) * (exp(-r * 3.6) * 0.95 + rings * 0.28 * (1.0 - r));
        col *= 1.0 + uHover * 0.55;
        float edgeGlow = smoothstep(0.70, 0.96, r) * (1.0 - smoothstep(0.96, 1.0, r));
        col += innerA * edgeGlow * 1.4;
        float alpha = smoothstep(1.0, 0.84, r) * (0.86 + 0.14 * swirl);
        gl_FragColor = vec4(col, alpha);
      }
    `,
  }))
  const portalVortex = new THREE.Mesh(trackG(new THREE.CircleGeometry(SANDBOX_PORTAL_RADIUS - 0.16, 36)), portalMat)
  portalGroup.add(portalVortex)

  // Outer riveted steampunk-cybernetic bezel + counter-rotating brass gear & cyan energy gimbal
  portalGroup.add(new THREE.Mesh(trackG(new THREE.TorusGeometry(SANDBOX_PORTAL_RADIUS, 0.24, 10, 40)), darkPlateMat))
  portalGroup.add(new THREE.Mesh(trackG(new THREE.TorusGeometry(SANDBOX_PORTAL_RADIUS + 0.20, 0.11, 8, 36)), brassGearMat))
  portalGroup.add(new THREE.Mesh(trackG(new THREE.TorusGeometry(SANDBOX_PORTAL_RADIUS - 0.18, 0.085, 8, 36)), cyanGlowMat))

  const outerGear = new THREE.Group()
  for (let i = 0; i < 16; i++) {
    const a = (i / 16) * Math.PI * 2
    const lug = new THREE.Mesh(trackG(new THREE.BoxGeometry(0.24, 0.34, 0.26)), i % 2 === 0 ? brassGearMat : copperMat)
    lug.position.set(Math.cos(a) * (SANDBOX_PORTAL_RADIUS + 0.26), Math.sin(a) * (SANDBOX_PORTAL_RADIUS + 0.26), 0)
    lug.rotation.z = a
    outerGear.add(lug)
  }
  portalGroup.add(outerGear)

  const innerGimbal = new THREE.Group()
  for (let i = 0; i < 4; i++) {
    const a = (i / 4) * Math.PI * 2
    const node = new THREE.Mesh(trackG(new THREE.OctahedronGeometry(0.22, 0)), cyanGlowMat)
    node.position.set(Math.cos(a) * (SANDBOX_PORTAL_RADIUS - 0.04), Math.sin(a) * (SANDBOX_PORTAL_RADIUS - 0.04), 0.18)
    innerGimbal.add(node)
  }
  portalGroup.add(innerGimbal)

  // Four hydraulic docking struts anchoring the stargate cleanly into the middle trunk
  for (const [dx, dy] of [[-1.65, 1.35], [1.65, 1.35], [-1.65, -1.35], [1.65, -1.35]]) {
    const strut = new THREE.Mesh(trackG(new THREE.CylinderGeometry(0.14, 0.18, 2.3, 8).rotateX(Math.PI / 2)), copperMat)
    strut.position.set(dx, dy, -1.05)
    portalGroup.add(strut)
  }

  // Invisible raycast hit disc for clicking/hovering the Fun Realm Sandbox portal
  const portalHit = new THREE.Mesh(
    trackG(new THREE.CylinderGeometry(SANDBOX_PORTAL_RADIUS + 0.35, SANDBOX_PORTAL_RADIUS + 0.35, 0.9, 16).rotateX(Math.PI / 2)),
    trackM(new THREE.MeshBasicMaterial({visible: false})),
  )
  portalHit.name = 'sandbox-portal-hit'
  portalHit.userData.sandbox = true
  portalGroup.add(portalHit)

  let hovered = false
  return {
    group,
    portalGroup,
    portalHit,
    setHovered(on) {
      hovered = Boolean(on)
    },
    setTheme(themeId) {
      const sp = themeId === 'steampunk'
      uPortalTheme.value = sp ? 1 : 0
      metalRimLight.color.set(sp ? '#ffe0ae' : '#cce2ff')
      steelMat.color.set(sp ? '#a49482' : '#8da2ba')
      steelMat.emissive.set(sp ? '#3d3228' : '#304052')
      darkPlateMat.color.set(sp ? '#726252' : '#5d7086')
      darkPlateMat.emissive.set(sp ? '#2b221a' : '#202c3a')
      cyanGlowMat.color.set(sp ? '#ffd67a' : '#5cf4ff')
      cyanGlowMat.emissive.set(sp ? '#ff9d2e' : '#22e2ff')
      violetGlowMat.color.set(sp ? '#ff9854' : '#ba7eff')
      violetGlowMat.emissive.set(sp ? '#d45822' : '#8f44ff')
    },
    update(dt, t, frozen) {
      const targetHover = hovered ? 1 : 0
      uPortalHover.value += (targetHover - uPortalHover.value) * Math.min(1, dt * 8)
      if (frozen) return
      chestGear.rotation.z -= dt * 0.55
      rotatingRing.rotation.z += dt * 0.18
      outerGear.rotation.z += dt * (0.28 + uPortalHover.value * 0.65)
      innerGimbal.rotation.z -= dt * (0.48 + uPortalHover.value * 0.9)
      const pulse = 1.40 + Math.sin(t * 2.4) * 0.30
      cyanGlowMat.emissiveIntensity = pulse + uPortalHover.value * 0.65
      violetGlowMat.emissiveIntensity = 1.25 + Math.cos(t * 2.0) * 0.28
      for (let i = 0; i < plasmaArcs.length; i++) {
        plasmaArcs[i].scale.x = 0.85 + Math.sin(t * 4.5 + i * 1.4) * 0.24
        plasmaArcs[i].scale.z = 0.85 + Math.cos(t * 4.1 + i * 1.7) * 0.24
      }
    },
    dispose() {
      group.removeFromParent()
      for (const g of geos) g.dispose()
      for (const m of ownMats) m.dispose()
    },
  }
}
