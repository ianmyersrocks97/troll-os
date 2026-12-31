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
import {computeBodyPose3D, createMorph3DState, deformPoint3D, homeForm, repertoire, setMorph3D, smooth, stepMorph3D} from '../genie/morph3d.mjs'
import {entityStyle, MORPH_ENTITIES} from '../genie/pantheon-styles.mjs'
import {createStyleRippleState, RIPPLE_MOTIFS} from '../genie/style-ripple.mjs'
import {POINT_COUNT} from '../genie/model3d-sampler.mjs'

export const CLOUD_SWIRL = 28
export const CLOUD_ORBIT = 4
export const CLOUD_POOL = CLOUD_SWIRL + CLOUD_ORBIT
const TAU = Math.PI * 2
const GOLDEN = 2.399963
/** The style of each mote is kept as a place in this list; 0 is his own violet. */
const COATS = [null, ...MORPH_ENTITIES], FRONT = .09, BALL = {width: 1, height: 1}
const DEFAULT_ANCHOR = {x: -2.32, y: .02, z: 1.07}
const mix = (a, b, k) => k === 1 ? b : a + (b - a) * k
const rowPool = () => Array.from({length: CLOUD_POOL}, () => new Array(8))

/**
 * Pure deterministic cloud layout for unit tests and rendering.
 * Returns array of [x, y, z, sx, sy, sz, tilt, heat] offsets around anchor.
 */
export function cloudPieces({t = 0, breathe = 1, condense = 0, lean = false} = {}) {
  const rows = rowPool()
  rows.length = fillCloud(rows, t, breathe, condense, lean)
  return rows
}

function fillCloud(rows, t, breathe, condense, lean) {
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
    const row = rows[i]
    row[0] = x; row[1] = baseY; row[2] = z
    row[3] = s * .85; row[4] = s * 1.5; row[5] = s * .85
    row[6] = baseAngle * .4 + .25 * Math.sin(t + i) * motion; row[7] = Math.min(1, heat)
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
    const row = rows[swirlCount + k]
    row[0] = x; row[1] = y; row[2] = z
    row[3] = s; row[4] = s * 1.2; row[5] = s
    row[6] = k + Math.sin(t * 1.1 + k) * .45 * motion; row[7] = .92
  }
  return swirlCount + CLOUD_ORBIT
}

export function createGenieCloud(THREE, {lean = false, entityStyle: initialStyle} = {}) {
  const root = new THREE.Group()
  root.name = 'Genie glyph cloud'
  root.visible = false

  const geometry = new THREE.OctahedronGeometry(1)
  const blocks = new THREE.BoxGeometry(2, 2, 2)
  const palettes = COATS.map(e => e && e.palette.map(hex => new THREE.Color(hex)))
  const material = new THREE.MeshBasicMaterial({toneMapped: false})
  const capacity = lean ? 128 : POINT_COUNT
  const motes = new THREE.InstancedMesh(geometry, material, capacity)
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
  const glows = RIPPLE_MOTIFS.map(m => new THREE.Color(m.glow))
  const tint = new THREE.Color()
  const moteColor = new THREE.Color()
  const rows = rowPool(), morph = createMorph3DState(), pose = {}, input = {}, q = {}
  const bounds = new Float64Array((capacity + 1) * 4)
  const pairs = Array.from({length: capacity + 1}, () => [null, 0])
  // A new style goes through him from the middle of his body outwards. A mote changes when the wave is there, so what a
  // change interrupted by another one leaves behind is simply what each mote still wears.
  const ripple = createStyleRippleState({duration: 1.2}), coat = new Uint8Array(capacity)
  let activeStyle = null, coatNow = 0, dressed = false, reach = 1.9, farthest = 0, clock = 0
  const empty = {}
  let closed = false, selected, count = 0, last = null, coverage = 0, startCoverage = 0, progress = 1
  function track(x, y, z, r) {
    const j = count++ * 4
    bounds[j] = x; bounds[j+1] = y; bounds[j+2] = z; bounds[j+3] = r
  }
  // actorCells consumes one scratch vector synchronously. Keep both the iterator
  // and each yielded pair in the pool, including the last one for the face.
  const result = {value: null, done: false}
  const iterator = {
    [Symbol.iterator]() { return this },
    next() {
      result.done = this.i >= count
      if (!result.done) {
        const j = this.i * 4, pair = pairs[this.i++]
        pair[0] = this.point.set(bounds[j], bounds[j+1], bounds[j+2])
        pair[1] = bounds[j+3]
        result.value = pair
      }
      return result
    },
  }

  return {
    root,
    get faceTexture() { return faceTex?.texture ?? null },
    get faceText() { return faceTex?.text ?? '' },
    setModel3D(entry) { selected = entry },
    get entityStyle() { return activeStyle },
    get ripple() { return ripple },
    update(options = empty) {
      const followHome = options.model3D === undefined && selected === undefined && !options.splitting
      const companion = followHome ? homeForm.pose : null
      const {
        visible = false, anchor = DEFAULT_ANCHOR, yaw = .11, t: time = 0, breathe = 1, condense = 0,
        emotion = 0, calm = false, reduced = false, colour = null, lean: leanOverride = lean,
        model3D = followHome ? homeForm.entry : selected ?? null,
        morphT, vx = companion?.vx, vy = companion?.vy, look = companion?.look,
        squash = companion?.squash, stir, stare = companion?.stare,
      } = options
      count = 0
      if (!visible || closed) {
        last = null
        root.visible = false
        motes.count = 0
        faceMesh.visible = false
        return
      }
      root.visible = true
      const style = entityStyle(options.entityStyle !== undefined ? options.entityStyle :
        initialStyle !== undefined ? initialStyle : homeForm.style)
      const baseColor = colour ? tint.copy(colour) : violet
      const still = calm || reduced || breathe <= 0
      if (style !== activeStyle) {
        const fromId = activeStyle?.id ?? 'default'
        activeStyle = style; coatNow = COATS.indexOf(style); dressed = false; farthest = 0
        // Seen for the first time, or held in place by the caller: he simply wears it.
        if (last == null || still || morphT >= 1) ripple.finish()
        else ripple.trigger(fromId, style?.id ?? 'default', BALL)
        if (!faceTex) faceMat.color.copy(coatNow ? palettes[coatNow][5] : white)
      }
      if (ripple.active) {
        if (still || morphT >= 1 || options.t == null && options.dt == null) ripple.finish()
        else ripple.step(Math.min(.1, Math.max(0, options.dt ?? time - clock)))
      }
      clock = time
      if (!ripple.active) coat.fill(coatNow)
      const front = ripple.active ? ripple.inRadius / ripple.maxRadius * reach : Infinity
      // The wave of the old style runs ahead: it only lights the motes, in its own colour, and has left him before the new one is through.
      const ahead = ripple.active && ripple.outRadius < ripple.maxRadius ? ripple.outRadius / ripple.maxRadius * reach : Infinity
      // ponytail: one mesh has one geometry, so blocks and wires change for all motes at once, when the wave has passed half of
      // him. A second InstancedMesh would let them change one by one.
      if (!dressed && front > reach * .5) {
        dressed = true
        material.wireframe = !!style?.wireframe
        motes.geometry = style?.blockGrid ? blocks : geometry
      }
      const stepped = style && style.fpsCap < 60
      const t = stepped ? Math.floor(time * style.fpsCap) / style.fpsCap : time
      const clay = !still && style?.squash ? style.squash * Math.sin(t * 8) : 0
      const entry = typeof model3D === 'string' ? repertoire.get(model3D) : model3D
      const dt = Math.max(0, stepped && options.t != null && last != null ? t - last : options.dt ?? (last == null ? 0 : t - last))
      if (entry !== morph.entry) {
        startCoverage = coverage
        progress = last == null ? 1 : 0
        setMorph3D(morph, entry)
      }
      last = t
      if (entry) {
        const automatic = options.t == null && options.dt == null ? 1 : progress + dt / morph.morphDuration
        progress = still ? 1 : Math.min(1, Math.max(0, morphT ?? automatic))
        coverage = mix(startCoverage, 1, smooth(progress))
        stepMorph3D(morph, dt, still, progress)
        input.time = t; input.dt = dt; input.breathe = breathe; input.calm = still
        input.vx = vx; input.vy = vy; input.look = look; input.squash = (squash ?? 0) + clay; input.stir = stir; input.stare = stare
        computeBodyPose3D(input, morph.weights, pose)
      } else coverage = 0
      const n = coverage < 1 ? fillCloud(rows, t, still ? 0 : breathe, condense, leanOverride) : CLOUD_POOL
      const total = coverage ? (leanOverride ? Math.min(capacity, 128) : capacity) : n
      const size = (options.scale ?? 1) * (1 - condense * .65)
      const ax = anchor.x ?? -2.32
      const ay = anchor.y ?? 0.02
      const az = anchor.z ?? 1.07

      for (let i = 0; i < total; i++) {
        const row = rows[i % n]
        let x = row[0], y = row[1], z = row[2], sx = row[3], sy = row[4], sz = row[5], tilt = row[6], heat = row[7]
        if (coverage) {
          const j = Math.floor(i * POINT_COUNT / total) * 6, a = morph.curPts
          deformPoint3D(a[j], a[j+1], a[j+2], pose, q)
          const s = (total === 128 ? .061 : .047) * size
          x = mix(x, q.x * size, coverage); y = mix(y, 1.23 + q.y * size, coverage); z = mix(z, q.z * size, coverage)
          sx = mix(i < n ? sx : 0, s, coverage); sy = mix(i < n ? sy : 0, s * 1.55, coverage); sz = mix(i < n ? sz : 0, s, coverage)
          tilt = mix(tilt, pose.roll + a[j+3] * .5, coverage)
          heat = mix(heat, Math.max(0, Math.min(1, .42 + .22 * q.z - .23 * a[j+3] + .3 * a[j+4])), coverage)
        }
        const away = Math.sqrt(x * x + (y - 1.23) * (y - 1.23) + z * z)
        if (away > farthest) farthest = away
        if (away < front) coat[i] = coatNow
        const style = COATS[coat[i]], palette = palettes[coat[i]]
        if (style) {
          const grid = style.snapPx * .014
          if (!still && style.spikeAmp) {
            const k = style.spikeAmp * (.45 + (stir ?? 0)) * Math.max(0, Math.sin(i * GOLDEN + t * 4)) ** 5
            x += (x - z * .2) * k; z += z * k; sy *= 1 + k
          }
          if (!still && style.waveAmp) y += style.waveAmp * Math.sin(x * 9 + z * 4 - t * 11)
          if (!still && style.cascade) y += ((i * GOLDEN + t * 2) % 1 - .5) * .12
          if (clay && style.squash && !coverage) { y += (y - 1.23) * clay; x *= 1 - clay }
          if (grid) { x = Math.round(x / grid) * grid; y = Math.round(y / grid) * grid; z = Math.round(z / grid) * grid }
          if (style.blockGrid) { sy = sz = sx; tilt = 0 }
          if (style.braid || style.hatch) { tilt = i % 2 ? .58 : -.58; sy *= 1.5 }
          if (style.paperWash) { sx *= style.impasto ? 2.3 : 1.6; sy *= style.impasto ? .67 : 1.2 }
        }
        pos.set(ax + x, Math.max(.06, ay + y), az + z)
        matrix.compose(pos, quat.setFromAxisAngle(zAxis, tilt), scale.set(sx, sy, sz))
        motes.setMatrixAt(i, matrix)
        if (Math.abs(away - front) < FRONT) moteColor.copy(glows[ripple.toMotif.index])
        else if (Math.abs(away - ahead) < FRONT) moteColor.copy(glows[ripple.fromMotif.index])
        else if (palette) {
          const index = style.rgbSplit ? 3 + i % 2 : style.blockGrid ? 1 + i % 4 : Math.min(5, Math.floor(heat * 6))
          moteColor.copy(palette[index])
        } else moteColor.copy(baseColor).lerp(white, Math.min(1, heat * 0.85))
        motes.setColorAt(i, moteColor)
        track(pos.x, pos.y, pos.z, Math.max(sx, sy, sz) * 1.35)
      }
      reach = Math.max(ripple.active ? reach : 1.2, farthest)
      motes.count = total
      motes.instanceMatrix.needsUpdate = true
      if (motes.instanceColor) motes.instanceColor.needsUpdate = true

      // Position & update the ASCII emoticon billboard over the Genie's head.
      const expr = options.text ?? companion?.text ?? faceForRoomEmotion(emotion, options)
      faceTex?.update(expr, style)
      const faceY = ay + (condense > 0.5 ? 1.42 : 2.38)
      const faceZ = az + 0.42
      const fScale = 1 - condense * 0.22
      let x = ax, y = faceY, z = faceZ, w = fScale, h = fScale
      if (coverage) {
        const f = morph.curFace
        deformPoint3D(f.x, f.y, f.z, pose, q)
        x += coverage * q.x * size; y = mix(y, ay + 1.23 + q.y * size, coverage); z = mix(z, az + q.z * size, coverage)
        w = mix(w, Math.max(.65, f.w * size * pose.radial / .68), coverage)
        h = mix(h, Math.max(.65, f.h * size * pose.stretch / .34), coverage)
      }
      faceMesh.position.set(x, y, z)
      faceMesh.rotation.set(0, yaw * .5 * (1 - coverage), coverage ? pose.roll * coverage : 0)
      faceMesh.scale.set(w, h, 1)
      faceMesh.visible = true
      track(x, y, z, .46 * Math.max(w, h))
    },
    outline(point) { iterator.point = point; iterator.i = 0; return iterator },
    dispose() {
      if (closed) return
      closed = true
      count = 0
      root.removeFromParent()
      motes.dispose()
      geometry.dispose()
      blocks.dispose()
      material.dispose()
      faceGeo.dispose()
      faceMat.dispose()
      faceTex?.dispose()
      root.clear()
    },
  }
}
