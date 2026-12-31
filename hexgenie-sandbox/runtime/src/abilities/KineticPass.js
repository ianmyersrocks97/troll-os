import * as THREE from 'three'

/**
 * Stage 2 — Semantic Kinetic Pass (Style-Invariant Motion Engine)
 *
 * Applies bone animations, procedural flame advection/flicker, snappy damped-spring
 * mechanical recoil, and block impact shock curves BEFORE any Style Cartridge shades
 * the geometry. This guarantees fire always moves like lively fire and guns always
 * cycle like rugged machinery across Knit, Clay, LEGO/Blocks, Origami, or Wireframe.
 */

const clamp01 = v => Math.max(0, Math.min(1, Number(v) || 0))

/**
 * Case Study A: High-frequency incommensurate flicker curve:
 *   I(t) = I_base + A1 * sin(w1 * t) + A2 * sin(w2 * t + phi)
 * Default w1=11.0, w2=17.3 are incommensurate to prevent robotic looping.
 */
export function evaluateFlameFlicker(
  t,
  { base = 1.0, a1 = 0.22, a2 = 0.14, w1 = 11.0, w2 = 17.3, phi = 1.17 } = {},
) {
  const time = Number(t) || 0
  return Math.max(0.15, base + a1 * Math.sin(w1 * time) + a2 * Math.sin(w2 * time + phi))
}

/**
 * Applies style-invariant Stage 2 flame kinetics directly to a procedural flame mesh:
 * - Buoyant advection along local +Y scaled by intensity & advectionSpeed
 * - Layered turbulent licking tongues displacing the upper 60% of the flame
 * - Tip pinch-off taper for sharp flame tongues
 * - Live updates to `aStructMask.g` (`kineticEnergy`) while preserving `vHeat` in `.a`
 */
export function stepFlameKinetics(flameMesh, t, kineticProfile = {}, intensity = 1.0) {
  const geo = flameMesh?.geometry
  const basePos = geo?.userData?.basePositions
  const posAttr = geo?.attributes?.position
  if (!posAttr || !basePos) {
    return { flickerIntensity: 1.0, advectionOffset: 0, peakDisplacement: 0 }
  }

  const activeCfg = kineticProfile?.active || kineticProfile || {}
  const advectionSpeed = Number(activeCfg.advectionSpeed ?? activeCfg.advection_speed ?? 3.8)
  const curlFreq = Number(activeCfg.curlNoiseFrequency ?? activeCfg.curl_noise_frequency ?? 2.4)
  const freqs = activeCfg.flickerFrequencies || activeCfg.flicker_frequencies || [11.0, 17.3]
  const tipPinchOff = activeCfg.tipPinchOff ?? activeCfg.tip_pinch_off ?? true

  const flickerIntensity = evaluateFlameFlicker(t, {
    base: 1.0,
    a1: 0.24 * intensity,
    a2: 0.15 * intensity,
    w1: Number(freqs[0]) || 11.0,
    w2: Number(freqs[1]) || 17.3,
  })

  const height = Math.max(0.1, Number(geo.userData.flameHeight) || 2.2)
  const maskAttr = geo.attributes.aStructMask
  const adv = t * advectionSpeed * (0.7 + 0.3 * intensity)
  let peakDisplacement = 0

  for (let i = 0; i < posAttr.count; i += 1) {
    const bx = basePos[i * 3]
    const by = basePos[i * 3 + 1]
    const bz = basePos[i * 3 + 2]
    const yNorm = clamp01(by / height)

    // Upper 60% turbulent licking tongues (zero displacement at yNorm <= 0.35 base core)
    const upperMask = THREE.MathUtils.smoothstep(yNorm, 0.28, 0.92)
    const angle = Math.atan2(bz, bx)

    // Layered curl-like displacement traveling upward along +Y
    const wave1 = Math.sin(by * curlFreq * 2.2 - adv + angle * 2.0)
    const wave2 = Math.cos(by * curlFreq * 3.7 - adv * 1.43 - angle * 3.0)
    const lateralX = (wave1 * 0.14 + wave2 * 0.08) * upperMask * intensity
    const lateralZ = (Math.cos(by * curlFreq * 2.5 - adv * 1.15 + angle * 2.0) * 0.14 - wave2 * 0.07) * upperMask * intensity

    // Buoyant vertical flame stretch + flickering tongue lick
    const stretchY = (0.08 * (flickerIntensity - 1.0) + 0.12 * upperMask * Math.max(0, wave1)) * height * 0.35
    const pinch = tipPinchOff ? 1.0 - THREE.MathUtils.smoothstep(yNorm, 0.68, 1.0) * (0.45 + 0.25 * Math.max(0, wave2)) : 1.0

    const nx = bx * pinch + lateralX
    const ny = by * (1.0 + (flickerIntensity - 1.0) * 0.12) + stretchY
    const nz = bz * pinch + lateralZ

    posAttr.setXYZ(i, nx, ny, nz)
    const disp = Math.hypot(nx - bx, ny - by, nz - bz)
    if (disp > peakDisplacement) peakDisplacement = disp

    if (maskAttr) {
      const kineticEnergy = clamp01(0.25 + upperMask * 0.45 + (flickerIntensity - 0.7) * 0.45)
      maskAttr.setY(i, kineticEnergy)
    }
  }

  posAttr.needsUpdate = true
  if (maskAttr) maskAttr.needsUpdate = true

  return {
    flickerIntensity,
    advectionOffset: adv,
    peakDisplacement,
  }
}

/**
 * Case Study B: High-acceleration, critically damped-spring mechanical recoil curve.
 * - Instantaneous kickback peak in 1-2 frames (~28-34ms)
 * - Crisp mechanical return with zero squishy rubbery wobble
 * Returns normalized impulse in [0..1].
 */
export function evaluateDampedRecoil(
  cycleElapsedSec,
  { kickDurationSec = 0.032, settleDurationSec = 0.14 } = {},
) {
  const t = Number(cycleElapsedSec) || 0
  if (t <= 0) return 0
  if (t < kickDurationSec) {
    const k = t / Math.max(1e-4, kickDurationSec)
    // Snappy ease-out kick to 1.0 in ~2 frames
    return 1.0 - (1.0 - k) * (1.0 - k)
  }
  const rem = t - kickDurationSec
  if (rem >= settleDurationSec) return 0
  const u = rem / Math.max(1e-4, settleDurationSec)
  // Critically damped return: strictly monotonic decay, zero squishy oscillation
  return Math.max(0, Math.exp(-5.5 * u) * (1.0 - u))
}

/**
 * Applies style-invariant Stage 2 mechanical firearm kinematics to a sub-rigged
 * weapon hierarchy (`root_receiver`, `bone_slide`, `bone_trigger`, `bone_barrel_cluster`,
 * `bone_barrel_tip`, `socket_eject`).
 */
export function stepFirearmKinetics(firearmRig, t, dt, kineticProfile = {}, state = null) {
  if (!firearmRig?.bones) {
    return { recoil: 0, slideOffset: 0, triggerAngle: 0, muzzleFlash: 0, ejectShell: false, barrelAngle: 0 }
  }
  const fireCfg = kineticProfile?.fire || kineticProfile || {}
  const idleCfg = kineticProfile?.idle || {}

  const blowbackDist = Number(fireCfg.slideBlowbackDist ?? fireCfg.slide_blowback_dist ?? 0.08)
  const rotaryRpm = Number(fireCfg.rotaryRpm ?? fireCfg.rotary_rpm ?? (firearmRig.variant === 'rotary' ? 1800 : 0))
  const fireRateHz = Number(fireCfg.fireRateHz ?? fireCfg.fire_rate_hz ?? (firearmRig.variant === 'rotary' ? 12.0 : 4.2))
  const ejectEnabled = fireCfg.ejectCasings ?? fireCfg.eject_casings ?? true
  const idleAmp = Number(idleCfg.amplitude ?? 0.01)

  const period = 1.0 / Math.max(0.5, fireRateHz)
  const shotIndex = Math.floor(Math.max(0, t) / period)
  const cycleElapsed = Math.max(0, t) - shotIndex * period
  const recoil = evaluateDampedRecoil(cycleElapsed)

  // Detect fresh shot edge for shell casing ejection
  let ejectShell = false
  if (state) {
    if (state.lastShotIndex === undefined) state.lastShotIndex = -1
    if (shotIndex > state.lastShotIndex) {
      state.lastShotIndex = shotIndex
      ejectShell = Boolean(ejectEnabled)
    }
  } else {
    ejectShell = Boolean(ejectEnabled && cycleElapsed < Math.max(0.02, dt || 0.016))
  }

  // 1. bone_slide: linear blowback away from muzzle (+Z when barrel aims -Z)
  const slideOffset = recoil * blowbackDist
  if (firearmRig.bones.bone_slide) {
    firearmRig.bones.bone_slide.position.z = (firearmRig.restSlideZ ?? 0.04) + slideOffset
  }

  // 2. bone_trigger: crisp rotational squeeze
  const triggerAngle = recoil > 0.02 ? 0.34 : 0.14
  if (firearmRig.bones.bone_trigger) {
    firearmRig.bones.bone_trigger.rotation.x = triggerAngle
  }

  // 3. root_receiver: micro-hover + crisp upward muzzle climb & rearward kick
  const hoverY = Math.sin(t * 2.4) * idleAmp
  if (firearmRig.bones.root_receiver) {
    firearmRig.bones.root_receiver.rotation.x = recoil * (firearmRig.variant === 'rotary' ? 0.055 : 0.11)
    firearmRig.bones.root_receiver.userData.recoilKickZ = recoil * (firearmRig.variant === 'rotary' ? 0.04 : 0.09)
    firearmRig.bones.root_receiver.userData.hoverOffsetY = hoverY
  }

  // 4. bone_barrel_cluster: high-RPM continuous spin for rotary miniguns
  let barrelAngle = 0
  if (firearmRig.bones.bone_barrel_cluster && rotaryRpm > 0) {
    const radPerSec = (rotaryRpm / 60) * Math.PI * 2
    firearmRig.bones.bone_barrel_cluster.rotation.z = (t * radPerSec) % (Math.PI * 2)
    barrelAngle = firearmRig.bones.bone_barrel_cluster.rotation.z
  }

  // Muzzle flash peaks during the first 45ms of each shot cycle
  const muzzleFlash = cycleElapsed < 0.048 ? 1.0 - cycleElapsed / 0.048 : 0.0

  return {
    recoil,
    slideOffset,
    triggerAngle,
    muzzleFlash,
    ejectShell,
    barrelAngle,
    shotIndex,
  }
}

/**
 * Lightweight block/shield impact decay state for localized `uImpactPoint` deformation.
 */
export function stepBlockImpactKinetics(impactState, dt) {
  if (!impactState) return 0
  if (impactState.strength > 0) {
    impactState.strength = Math.max(0, impactState.strength - Math.max(0, dt) * 2.8)
  }
  return impactState.strength
}
