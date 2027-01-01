// Step 16 of 16: Cinematic Horror Camera.
// Dynamic low-slung handheld camera movement reacting to stride bob, breathing sway,
// sidestep Dutch-tilt, strike recoil, and nearby monster encounter tension.
// Strictly freezes on ALL-STOP (`frozen === true`) and calms to 35% amplitude in KidMode.

export function createCinematicHorrorCamera() {
  let enabled = false
  let age = 0
  let walkBlend = 0
  let recoil = 0
  let recoilSide = 1
  let smoothRoll = 0
  let smoothFov = 68
  let tension = 0

  function triggerRecoil(strength = 1.0, side = null) {
    recoil = Math.min(1.8, recoil + Math.max(0.2, strength))
    recoilSide = side === null ? -recoilSide : side
  }

  function reset() {
    age = 0
    walkBlend = 0
    recoil = 0
    smoothRoll = 0
    smoothFov = 68
    tension = 0
  }

  function apply(dt, {
    baseX = 0, baseY = 1.55, baseZ = 0, baseYaw = 0, basePitch = 0,
    moveSpeed = 0, sidestepDir = 0, monsterDist = 99,
    kidMode = false, frozen = false, locked = false,
  } = {}) {
    if (!enabled || locked) {
      return {x: baseX, y: baseY, z: baseZ, yaw: baseYaw, pitch: basePitch, roll: 0, fov: 68, tension: 0}
    }
    const amp = kidMode ? 0.35 : 1.0
    if (!frozen) {
      const step = Math.max(0, Math.min(0.05, Number.isFinite(dt) ? dt : 0))
      age += step
      const targetWalk = Math.min(1, moveSpeed / 3.2)
      walkBlend += (targetWalk - walkBlend) * Math.min(1, step * 8.0)
      recoil = Math.max(0, recoil - step * 4.2)
      const targetTension = monsterDist < 6.5 ? Math.max(0, (6.5 - monsterDist) / 5.2) : 0
      tension += (targetTension - tension) * Math.min(1, step * 3.5)
    }

    // Low-slung handheld stance (-0.11m base drop, dipping slightly deeper under dread/motion)
    const lowSlungOffset = (-0.11 - 0.04 * tension - 0.03 * walkBlend) * amp
    const breatheY = Math.sin(age * 1.9) * 0.014 * amp
    const breatheX = Math.cos(age * 1.1) * 0.012 * amp
    const strideY = Math.abs(Math.sin(age * 7.8)) * -0.042 * walkBlend * amp
    const strideRoll = Math.sin(age * 3.9) * 0.018 * walkBlend * amp

    // Encounter dread tremor (kept low-frequency <= 2.5 Hz + tiny damped envelope)
    const dreadShake = tension * 0.012 * amp
    const tremorYaw = (Math.sin(age * 5.2) * 0.6 + Math.cos(age * 3.1) * 0.4) * dreadShake
    const tremorPitch = (Math.cos(age * 4.4) * 0.5 + Math.sin(age * 2.7) * 0.5) * dreadShake

    // Sidestep / dread Dutch tilt + kickback recoil
    const targetRoll = (sidestepDir * -0.095 + tension * 0.055 * Math.sin(age * 0.7 + 0.8) + strideRoll + recoil * 0.065 * recoilSide) * amp
    if (!frozen) smoothRoll += (targetRoll - smoothRoll) * Math.min(1, Math.max(0.01, dt) * 10.0)

    const recoilPitch = recoil * 0.065 * amp
    const targetFov = 68 - tension * 6.5 * amp + recoil * 2.6 * amp
    if (!frozen) smoothFov += (targetFov - smoothFov) * Math.min(1, Math.max(0.01, dt) * 5.5)

    // Compute world-space lateral offset from yaw
    const cosY = Math.cos(baseYaw), sinY = Math.sin(baseYaw)
    return {
      x: baseX + cosY * breatheX,
      y: Math.max(0.55, baseY + lowSlungOffset + breatheY + strideY),
      z: baseZ - sinY * breatheX,
      yaw: baseYaw + tremorYaw + recoil * 0.028 * recoilSide * amp,
      pitch: Math.max(-1.2, Math.min(1.2, basePitch + tremorPitch + recoilPitch + 0.025 * tension * amp)),
      roll: smoothRoll,
      fov: Math.max(54, Math.min(78, smoothFov)),
      tension,
    }
  }

  return {
    setEnabled: on => { enabled = Boolean(on) },
    isEnabled: () => enabled,
    triggerRecoil,
    reset,
    apply,
  }
}
