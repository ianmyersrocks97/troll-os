// 3D flowy interconnected Genie aura + orbiting ASCII symbols + crisp ASCII emoticon
// billboard head. Decorates the admitted Genie GLB (and acts as the condensed swirling
// cloud during the lightning split while the second god pack loads).
//
// Invariants (M8, M10, T17, T19, T21, T22):
// - Opaque geometry & alpha-cutout face plane (alpha = 1, normal blending) so WebGL2
//   transparent-canvas compositing never obscures the 2D night sky.
// - Zero requestAnimationFrame of its own; driven strictly by life.now and faded by life.breathe.
// - Fixed GPU pool allocated once at createSpace(); zero per-frame allocations.
// - Exposes outline(point) for partial redraws (space.mjs actorCells) so zero ghost traces remain.
// - Zero imports from arena/.
import {createFaceTexture, faceForRoomEmotion} from '../ascii-face.mjs'

export const CLOUD_SWIRL = 28
export const CLOUD_ORBIT = 4
export const CLOUD_POOL = CLOUD_SWIRL + CLOUD_ORBIT
const TAU = Math.PI * 2
const GOLDEN = 2.399963

/**
 * Pure deterministic cloud layout for unit tests and rendering.
 * Returns array of [x, y, z, sx, sy, sz, tilt, heat] offsets around anchor.
 */
export function cloudPieces({t = 0, breathe = 1, condense = 0, lean = false} = {}) {
  const rows = []
  const motion = Math.max(0, Math.min(1, breathe))
  const c = Math.max(0, Math.min(1, condense))
  const swirlCount = lean ? 14 : CLOUD_SWIRL

  // Sinuous interconnected glyph-stream ribbons spiraling around torso & tail.
  // Phase stays anchored to `t` and only displacement amplitude scales with `breathe`
  // so fading to sleep never rewinds elapsed phase (B2).
  for (let i = 0; i < swirlCount; i++) {
    const u = i / swirlCount
    const baseAngle = u * TAU * 2.5 + i * GOLDEN * 0.15
    const a = baseAngle + Math.sin(t * (1.05 + (i % 3) * 0.18) + i * 0.7) * 0.45 * motion
    const baseR = (0.58 - u * 0.34) * (1 - c * 0.72) + c * 0.14
    const baseY = (0.18 + u * 1.95) * (1 - c * 0.42) + c * 1.25 + Math.sin(t * 1.2 + i * 0.9) * 0.06 * motion
    const wave = Math.sin(u * 5.0 - t * 2.1) * 0.14 * (1 - c) * motion
    const x = Math.cos(a) * baseR + wave
    const z = Math.sin(a) * baseR * 0.75 + 0.12
    const s = (0.065 + 0.025 * (i % 3)) * (0.85 + 0.35 * c)
    const heat = (i % 5 === 0 ? 0.85 : 0.25) + c * 0.35
    rows.push([x, baseY, z, s * 0.85, s * 1.5, s * 0.85, baseAngle * 0.4 + 0.25 * Math.sin(t + i) * motion, Math.min(1, heat)])
  }

  // Four glowing orbital ASCII beacons (@ # * O) juggling above the shoulders.
  for (let k = 0; k < CLOUD_ORBIT; k++) {
    const baseAngle = k * TAU / CLOUD_ORBIT + 0.35
    const a = baseAngle + Math.sin(t * 0.95 + k * 1.57) * 0.38 * motion
    const r = 0.82 * (1 - c * 0.78) + c * 0.16
    const x = Math.cos(a) * r
    const y = (2.15 + Math.sin(t * 1.5 + k * 1.7) * 0.16 * motion) * (1 - c * 0.35) + c * 1.32
    const z = Math.sin(a) * r * 0.52 + 0.28
    const s = 0.105 * (1 + 0.25 * c)
    rows.push([x, y, z, s, s * 1.2, s, k + Math.sin(t * 1.1 + k) * 0.45 * motion, 0.92])
  }
  return rows
}

export function createGenieCloud(THREE, {lean = false} = {}) {
  const root = new THREE.Group()
  root.name = 'Genie glyph cloud'
  root.visible = false

  const geometry = new THREE.OctahedronGeometry(1)
  const material = new THREE.MeshBasicMaterial({toneMapped: false})
  const motes = new THREE.InstancedMesh(geometry, material, CLOUD_POOL)
  motes.name = 'Genie swirl motes'
  motes.frustumCulled = false
  motes.setColorAt(0, new THREE.Color('#ffffff'))
  motes.count = 0
  root.add(motes)

  // Crisp opaque alpha-cutout ASCII emoticon face billboard (M10).
  const hasDoc = typeof document !== 'undefined' && typeof document.createElement === 'function'
  const faceTex = hasDoc ? createFaceTexture(THREE, {width: 256, height: 128}) : null
  const faceGeo = new THREE.PlaneGeometry(0.68, 0.34)
  const faceMat = new THREE.MeshBasicMaterial({
    map: faceTex?.texture ?? null,
    color: faceTex ? 0xffffff : 0xfdf6ff,
    alphaTest: 0.45,
    transparent: false,
    toneMapped: false,
    side: THREE.DoubleSide,
  })
  const faceMesh = new THREE.Mesh(faceGeo, faceMat)
  faceMesh.name = 'Genie ASCII face'
  faceMesh.frustumCulled = false
  faceMesh.visible = false
  root.add(faceMesh)

  const matrix = new THREE.Matrix4()
  const pos = new THREE.Vector3()
  const scale = new THREE.Vector3()
  const quat = new THREE.Quaternion()
  const zAxis = new THREE.Vector3(0, 0, 1)
  const violet = new THREE.Color('#b79aff')
  const white = new THREE.Color('#fdf6ff')
  const tint = new THREE.Color()
  const moteColor = new THREE.Color()
  const live = []
  let closed = false

  return {
    root,
    get faceTexture() { return faceTex?.texture ?? null },
    get faceText() { return faceTex?.text ?? '' },
    update({
      visible = false,
      anchor = {x: -2.32, y: 0.02, z: 1.07},
      yaw = 0.11,
      t = 0,
      breathe = 1,
      condense = 0,
      emotion = 0,
      calm = false,
      reduced = false,
      splitting = false,
      contact = false,
      colour = null,
      lean: leanOverride = lean,
    } = {}) {
      live.length = 0
      if (!visible || closed) {
        root.visible = false
        motes.count = 0
        faceMesh.visible = false
        return
      }
      root.visible = true
      const baseColor = colour ? tint.copy(colour) : violet
      const rows = cloudPieces({t, breathe: calm || reduced ? 0 : breathe, condense, lean: leanOverride})
      const ax = anchor.x ?? -2.32
      const ay = anchor.y ?? 0.02
      const az = anchor.z ?? 1.07

      for (let i = 0; i < rows.length && i < CLOUD_POOL; i++) {
        const [ox, oy, oz, sx, sy, sz, tilt, heat] = rows[i]
        pos.set(ax + ox, Math.max(0.06, ay + oy), az + oz)
        matrix.compose(pos, quat.setFromAxisAngle(zAxis, tilt), scale.set(sx, sy, sz))
        motes.setMatrixAt(i, matrix)
        moteColor.copy(baseColor).lerp(white, Math.min(1, heat * 0.85))
        motes.setColorAt(i, moteColor)
        live.push([pos.x, pos.y, pos.z, Math.max(sx, sy, sz) * 1.35])
      }
      motes.count = rows.length
      motes.instanceMatrix.needsUpdate = true
      if (motes.instanceColor) motes.instanceColor.needsUpdate = true

      // Position & update the ASCII emoticon billboard over the Genie's head.
      const expr = faceForRoomEmotion(emotion, {t, calm, reduced, breathe, splitting, contact})
      faceTex?.update(expr)
      const faceY = ay + (condense > 0.5 ? 1.42 : 2.38)
      const faceZ = az + 0.42
      faceMesh.position.set(ax, faceY, faceZ)
      faceMesh.rotation.set(0, yaw * 0.5, 0)
      const fScale = 1 - condense * 0.22
      faceMesh.scale.set(fScale, fScale, 1)
      faceMesh.visible = true
      live.push([ax, faceY, faceZ, 0.46 * fScale])
    },
    * outline(point) {
      for (const [x, y, z, r] of live) yield [point.set(x, y, z), r]
    },
    dispose() {
      if (closed) return
      closed = true
      live.length = 0
      root.removeFromParent()
      motes.dispose()
      geometry.dispose()
      material.dispose()
      faceGeo.dispose()
      faceMat.dispose()
      faceTex?.dispose()
      root.clear()
    },
  }
}
