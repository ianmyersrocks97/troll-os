// High-impact 3D choreography FX for the Home Room: vertical lightning cleave,
// floor shockwave rings, forked palm-contact convergence arcs, rising amethyst shards,
// violet mist columns, and rate-limited chamber light flashes.
//
// Invariants (M9, T17, T18, T20, T22, T23):
// - Leaves prop-fx.mjs KINDS and POOL completely untouched.
// - Dedicated instanced pool allocated & uploaded once in createSpace().
// - Opaque bright geometry sized for 4x6 px cell engraving (normal blending, alpha = 1).
// - Scales existing room.lights from baseIntensity (never adds/removes lights).
// - Caps chamber flashes at <= 3 flashes per second (334 ms minimum interval).
// - Exposes outline(point) and flashing so space.mjs forces full frames during flashes
//   and covers every active piece during partial redraws.
import {HIT_MS} from './staging.mjs'

export const CHOREO_KINDS = Object.freeze(['lightning', 'shockwave', 'converge', 'mist'])
export const CHOREO_POOL = 96
export const MIN_FLASH_GAP_MS = 334 // <= 3 flashes / sec (M9)
const TAU = Math.PI * 2
const GOLDEN = 2.399963
const clamp = (v, a = 0, b = 1) => Math.min(b, Math.max(a, v))
const swell = t => Math.sin(Math.PI * clamp(t))
const out = t => 1 - (1 - clamp(t)) ** 2

const shapes = {
  // Dramatic vertical ceiling-to-floor jagged lightning bolt + side forks + impact flash.
  lightning: t => {
    const on = t < 0.34 || (t > 0.42 && t < 0.72) ? 1 : 0
    const bend = t < 0.38 ? 1 : -1
    const rows = []
    let x = 0, y = 4.6
    const zig = [0.18, -0.22, 0.28, -0.14, 0.24, -0.20, 0.16, -0.10, 0.04, 0.0]
    for (let i = 0; i < zig.length; i++) {
      const nx = bend * zig[i], ny = 4.6 - (i + 1) * 0.455
      const dx = nx - x, dy = ny - y
      if (on) {
        rows.push([(x + nx) / 2, (y + ny) / 2, 0.08, 0.095, Math.hypot(dx, dy) * 0.62, 0.095, -Math.atan2(dx, dy), 1.0])
        if (i === 3 || i === 6) {
          const side = i === 3 ? -1 : 1
          rows.push([nx + side * 0.34, ny - 0.18, 0.08, 0.055, 0.42, 0.055, side * 0.75, 0.82])
        }
      }
      x = nx; y = ny
    }
    const core = swell(t / 0.85) * 0.36
    rows.push([0, 0.14, 0.1, core * 1.4, core * 0.9, core, 0, 1.0])
    return rows
  },

  // Double expanding electric shockwave ring along the reflective floor + upward sparks.
  shockwave: t => [0, 0.28].flatMap(late => {
    const u = (t - late) / (1 - late)
    if (u <= 0 || u >= 1) return []
    const rows = []
    for (let i = 0; i < 16; i++) {
      const a = (i + late * 3) * TAU / 16
      const r = 0.22 + 1.55 * out(u)
      const s = 0.11 * (1 - u) + 0.025
      rows.push([Math.cos(a) * r, 0.08, Math.sin(a) * r * 0.78, s * 1.6, s * 0.85, s, 0, 0.78 * (1 - u)])
    }
    return rows
  }),

  // High-five / palm-contact forked lightning burst + rising glowing amethyst crystal shards.
  converge: t => {
    const rows = []
    const flash = swell(t / 0.75) * 0.28
    rows.push([0, 0, 0.12, flash, flash * 1.2, flash, 0, 1.0])
    // Two jagged arcs leaping upward & outward from clasped palms.
    if (t < 0.65) {
      for (const side of [-1, 1]) {
        for (let i = 0; i < 4; i++) {
          const k = (i + 1) / 4
          const rx = side * (0.28 + k * 0.95)
          const ry = 0.22 + k * 1.15 + (i % 2 ? 0.12 : -0.1)
          const s = 0.075 * (1 - t * 0.6)
          rows.push([rx, ry, 0.12, s, 0.34 * (1 - t * 0.4), s, side * (-0.55 - i * 0.12), 0.95])
        }
      }
    }
    // Ten rising amethyst crystal shards drifting up around the pair.
    for (let i = 0; i < 10; i++) {
      const a = i * GOLDEN + t * 1.6
      const r = 0.32 + 0.85 * out(t) + (i % 3) * 0.18
      const y = -0.15 + out(t) * (1.2 + (i % 4) * 0.25)
      const s = (0.08 + 0.025 * (i % 3)) * swell(t)
      rows.push([Math.cos(a) * r, y, Math.sin(a) * r * 0.55 + 0.15, s * 0.8, s * 1.75, s * 0.8, a * 0.3, i % 3 === 0 ? 0.9 : 0.35])
    }
    return rows
  },

  // Swirling violet mist column for god materialization.
  mist: t => Array.from({length: 14}, (_, i) => {
    const a = i * GOLDEN + t * 3.8
    const r = (0.48 - 0.18 * t) + 0.08 * (i % 3)
    const y = (i / 14) * 1.9 + t * 0.35
    const s = swell(t) * (0.095 + 0.025 * (i % 3))
    return [Math.cos(a) * r, y, Math.sin(a) * r * 0.65, s, s * 1.55, s, a * 0.2, i % 4 === 0 ? 0.85 : 0.2]
  }),
}

export function choreoPieces(kind, age, life = HIT_MS) {
  if (!Object.hasOwn(shapes, kind) || !(age >= 0) || age >= life) return []
  return shapes[kind](age / life).filter(row => row[3] > 0.005)
}

/**
 * Owner-approved (2026-12-25 Q4 override) floating ambient amethyst crystal clusters &
 * drifting arcane motes in the 3D Home Room. Pure & deterministic in t, fades motion to
 * zero with `breathe` so the room still sleeps at 0 frames, and stays within CHOREO_POOL.
 */
export function ambientCrystalPieces({t = 0, breathe = 1, lean = false} = {}) {
  const m = clamp(breathe)
  // Right pedestal amethyst cluster (5 shards) + left alcove drifting shards (3 shards).
  // Phase stays on `t` while amplitude scales by `breathe` so settling to sleep never rewinds (B2).
  const specs = lean
    ? [
        [3.11, 2.35, 0.43, 0.14, 0.34, 0.12, 0.0],
        [2.65, 1.95, 0.65, 0.09, 0.22, 0.08, 1.4],
        [3.55, 2.05, 0.25, 0.09, 0.22, 0.08, 2.8],
        [-3.55, 2.25, 0.35, 0.10, 0.24, 0.09, 4.1],
      ]
    : [
        [3.11, 2.38, 0.43, 0.15, 0.36, 0.13, 0.0],
        [2.62, 1.92, 0.68, 0.10, 0.24, 0.09, 1.1],
        [3.58, 2.04, 0.24, 0.10, 0.25, 0.09, 2.2],
        [2.85, 2.75, 0.18, 0.08, 0.18, 0.08, 3.3],
        [3.42, 1.68, 0.72, 0.08, 0.19, 0.08, 4.4],
        [-3.52, 2.30, 0.35, 0.11, 0.26, 0.10, 1.8],
        [-3.82, 1.88, 0.72, 0.08, 0.19, 0.08, 3.6],
        [-3.25, 2.78, 0.05, 0.07, 0.17, 0.07, 5.1],
      ]
  return specs.map(([x, y, z, w, h, d, offset], i) => {
    const bob = m ? Math.sin(t * 1.45 + offset) * 0.12 * m : 0
    const tilt = m ? Math.sin(t * 0.9 + offset) * 0.22 * m : 0
    const heat = 0.35 + (m ? 0.35 * (0.5 + 0.5 * Math.sin(t * 2.1 + offset)) * m : 0) + (i === 0 ? 0.2 : 0)
    return [x, y + bob, z, w, h, d, tilt, clamp(heat)]
  })
}

/** Pure rate limiter enforcing at most 3 chamber flashes per second (M9). */
export function createFlashGate(minGapMs = MIN_FLASH_GAP_MS) {
  let lastTrigger = -Infinity
  let activeUntil = -Infinity
  return {
    trigger(now, durationMs = 240) {
      if (now - lastTrigger < minGapMs) return false
      lastTrigger = now
      activeUntil = now + durationMs
      return true
    },
    strength(now) {
      if (now >= activeUntil || now < lastTrigger) return 0
      const u = (now - lastTrigger) / Math.max(1, activeUntil - lastTrigger)
      return Math.sin(Math.PI * clamp(u))
    },
    reset() { lastTrigger = -Infinity; activeUntil = -Infinity },
  }
}

export function createFxChoreo(THREE) {
  const geometry = new THREE.OctahedronGeometry(1)
  const material = new THREE.MeshBasicMaterial({toneMapped: false})
  const root = new THREE.InstancedMesh(geometry, material, CHOREO_POOL)
  root.name = 'Choreography FX'
  root.frustumCulled = false
  root.setColorAt(0, new THREE.Color('#ffffff'))
  root.count = 0
  root.visible = false

  const matrix = new THREE.Matrix4()
  const place = new THREE.Vector3()
  const size = new THREE.Vector3()
  const turn = new THREE.Quaternion()
  const front = new THREE.Vector3(0, 0, 1)
  const tint = new THREE.Color()
  const white = new THREE.Color(1, 0.96, 1)
  const live = []
  const gate = createFlashGate()
  let lastScaledLights = null
  let isFlashing = false
  let closed = false

  function restoreLights(lights) {
    if (!lights) return
    for (const light of Object.values(lights)) {
      if (light && Number.isFinite(light.userData?.baseIntensity)) {
        light.intensity = light.userData.baseIntensity
      }
    }
  }

  return {
    root,
    get flashing() { return isFlashing },
    triggerFlash(now, durationMs = 240) { return gate.trigger(now, durationMs) },
    /** Draw active bursts + optional ambient chamber crystals and apply rate-limited light scaling. */
    draw(bursts, {now = 0, lights = null, reduced = false, ambient = null} = {}) {
      live.length = 0
      if (lastScaledLights && lastScaledLights !== lights) restoreLights(lastScaledLights)
      lastScaledLights = lights

      const flashPower = reduced ? 0 : gate.strength(now)
      isFlashing = flashPower > 0.02
      if (lights) {
        for (const [role, light] of Object.entries(lights)) {
          if (!light || !Number.isFinite(light.userData?.baseIntensity)) continue
          const boost = role === 'rim' ? 1 + flashPower * 1.4 : 1 + flashPower * 0.65
          light.intensity = light.userData.baseIntensity * boost
        }
      }

      if (!reduced) {
        for (const {kind, age, at, colour, size: big = 1, life} of bursts) {
          for (const [x, y, z, w, h, d, tilt, heat] of choreoPieces(kind, age, life)) {
            if (live.length === CHOREO_POOL || big <= 0) break
            place.set(at.x + x * big, Math.max(0.05, at.y + y * big), at.z + z * big)
            matrix.compose(place, turn.setFromAxisAngle(front, tilt), size.set(w * big, h * big, d * big))
            root.setMatrixAt(live.length, matrix)
            root.setColorAt(live.length, tint.copy(colour).lerp(white, 0.8 * clamp(heat)))
            live.push([place.x, place.y, place.z, Math.max(w, h, d) * big * 1.2])
          }
        }
        if (ambient?.enabled) {
          const base = ambient.colour ?? white
          for (const [x, y, z, w, h, d, tilt, heat] of ambientCrystalPieces(ambient)) {
            if (live.length === CHOREO_POOL) break
            place.set(x, Math.max(0.05, y), z)
            matrix.compose(place, turn.setFromAxisAngle(front, tilt), size.set(w, h, d))
            root.setMatrixAt(live.length, matrix)
            root.setColorAt(live.length, tint.copy(base).lerp(white, 0.72 * clamp(heat)))
            live.push([place.x, place.y, place.z, Math.max(w, h, d) * 1.3])
          }
        }
      }

      root.count = live.length
      root.visible = live.length > 0
      root.instanceMatrix.needsUpdate = true
      if (root.instanceColor) root.instanceColor.needsUpdate = true
    },
    clear(lights = lastScaledLights) {
      gate.reset()
      isFlashing = false
      restoreLights(lights)
      live.length = 0
      root.count = 0
      root.visible = false
    },
    * outline(point) {
      for (const [x, y, z, r] of live) yield [point.set(x, y, z), r]
    },
    dispose() {
      if (closed) return
      closed = true
      this.clear()
      root.removeFromParent()
      root.dispose()
      geometry.dispose()
      material.dispose()
    },
  }
}
