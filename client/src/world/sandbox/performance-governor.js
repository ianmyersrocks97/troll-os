// Hybrid Performance Governor (Build Guide §6): boot capability probe, rolling 5s FPS/frame-time window,
// asymmetric hysteresis (3s step-down, 30s step-up), live VRAM/RAM/thermal/battery telemetry, and capped manual overrides.
// Pure ES module: zero DOM or network dependencies.

export const RenderTier = Object.freeze({
  TIER_2D: 0,
  TIER_2_5D: 1,
  TIER_3D: 2,
})

export const TIER_NAMES = Object.freeze({
  [RenderTier.TIER_2D]: '2D',
  [RenderTier.TIER_2_5D]: '2.5D',
  [RenderTier.TIER_3D]: '3D',
})

const PREF_STORAGE_MAP = new Map([
  ['AUTO', 'AUTO'],
  ['auto', 'AUTO'],
  ['0', RenderTier.TIER_2D],
  ['2d', RenderTier.TIER_2D],
  ['2D', RenderTier.TIER_2D],
  ['1', RenderTier.TIER_2_5D],
  ['25d', RenderTier.TIER_2_5D],
  ['2.5d', RenderTier.TIER_2_5D],
  ['2.5D', RenderTier.TIER_2_5D],
  ['2', RenderTier.TIER_3D],
  ['3d', RenderTier.TIER_3D],
  ['3D', RenderTier.TIER_3D],
])

export function normalizeUserPreference(value) {
  if (value === RenderTier.TIER_2D || value === RenderTier.TIER_2_5D || value === RenderTier.TIER_3D) {
    return value
  }
  if (typeof value === 'string') {
    const key = value.trim()
    if (PREF_STORAGE_MAP.has(key)) return PREF_STORAGE_MAP.get(key)
    const lower = key.toLowerCase()
    if (PREF_STORAGE_MAP.has(lower)) return PREF_STORAGE_MAP.get(lower)
  }
  return 'AUTO'
}

export function defaultCapReason(ceiling) {
  if (ceiling === RenderTier.TIER_2D) {
    return '2D mode is locked on right now to keep your system smooth and responsive.'
  }
  if (ceiling === RenderTier.TIER_2_5D) {
    return '2.5D card mode is active to keep frame pacing steady on this hardware.'
  }
  return null
}

export function resolveActiveTier(userPreference, hardwareCeiling, ceilingReason = null) {
  const pref = normalizeUserPreference(userPreference)
  const ceiling = (
    hardwareCeiling === RenderTier.TIER_2D ||
    hardwareCeiling === RenderTier.TIER_2_5D ||
    hardwareCeiling === RenderTier.TIER_3D
  )
    ? hardwareCeiling
    : RenderTier.TIER_2D

  if (pref === 'AUTO') {
    return {
      userPreference: 'AUTO',
      hardwareCeiling: ceiling,
      activeTier: ceiling,
      isManualCapped: false,
      capReason: null,
    }
  }

  // Downgrading is always allowed; upgrading above hardwareCeiling is clamped.
  if (pref > ceiling) {
    return {
      userPreference: pref,
      hardwareCeiling: ceiling,
      activeTier: ceiling,
      isManualCapped: true,
      capReason: ceilingReason ?? defaultCapReason(ceiling) ?? 'Locked to lower visual tier to maintain OS responsiveness.',
    }
  }

  return {
    userPreference: pref,
    hardwareCeiling: ceiling,
    activeTier: pref,
    isManualCapped: false,
    capReason: null,
  }
}

export function probeHardwareCeiling({
  webgl2 = true,
  isSoftwareRenderer = false,
  maxDrawBuffers = 8,
  maxColorAttachments = 8,
  hasFloatColor = true,
  lean = false,
  deviceMemoryGb = null,
  vramTotalGb = null,
  batterySaver = false,
  thermalCritical = false,
} = {}) {
  if (!webgl2) {
    return {ceiling: RenderTier.TIER_2D, reason: '2D mode is locked on because WebGL2 is unavailable on this device.'}
  }
  if (isSoftwareRenderer) {
    return {ceiling: RenderTier.TIER_2D, reason: '2D mode is locked on because this device is using a software renderer.'}
  }
  if (!hasFloatColor || maxDrawBuffers < 4 || maxColorAttachments < 4) {
    return {ceiling: RenderTier.TIER_2D, reason: '2D mode is locked on because the graphics adapter lacks required WebGL2 targets.'}
  }
  if (thermalCritical) {
    return {ceiling: RenderTier.TIER_2D, reason: '2D mode is locked on due to critical thermal throttling.'}
  }
  if (Number.isFinite(deviceMemoryGb) && deviceMemoryGb < 4) {
    return {ceiling: RenderTier.TIER_2D, reason: '2D mode is locked on due to low system memory (under 4 GB RAM).'}
  }
  if (Number.isFinite(vramTotalGb) && vramTotalGb < 1.5) {
    return {ceiling: RenderTier.TIER_2D, reason: '2D mode is locked on due to low graphics memory (under 1.5 GB VRAM).'}
  }

  if (batterySaver) {
    return {ceiling: RenderTier.TIER_2_5D, reason: '2.5D card mode is capped while battery saver is active.'}
  }
  if (Number.isFinite(deviceMemoryGb) && deviceMemoryGb < 8) {
    return {ceiling: RenderTier.TIER_2_5D, reason: '2.5D card mode is capped for steady responsiveness under 8 GB RAM.'}
  }
  if (Number.isFinite(vramTotalGb) && vramTotalGb < 3) {
    return {ceiling: RenderTier.TIER_2_5D, reason: '2.5D card mode is capped for steady responsiveness under 3 GB VRAM.'}
  }

  return {ceiling: RenderTier.TIER_3D, reason: null}
}

function readStoredPreference(storage, key) {
  if (!storage || typeof storage.getItem !== 'function') return null
  try {
    const raw = storage.getItem(key)
    if (raw === null || raw === undefined) return null
    return normalizeUserPreference(JSON.parse(raw))
  } catch {
    return null
  }
}

function savePreference(storage, key, pref) {
  if (!storage || typeof storage.setItem !== 'function') return false
  try {
    storage.setItem(key, JSON.stringify(pref))
    return true
  } catch {
    return false
  }
}

function telemetryLimit(telemetry) {
  if (telemetry.thermalCritical) {
    return {ceiling: RenderTier.TIER_2D, reason: '2D mode is locked on due to critical thermal throttling.'}
  }
  if (telemetry.ramPressure === 'critical' || telemetry.ramPressure === 'severe') {
    return {ceiling: RenderTier.TIER_2D, reason: '2D mode is locked on due to severe memory pressure.'}
  }
  if (telemetry.vramGovernorMode === 'CRITICAL' || (Number.isFinite(telemetry.vramPct) && telemetry.vramPct >= 0.85)) {
    return {ceiling: RenderTier.TIER_2D, reason: '2D mode is locked on while graphics memory is critical.'}
  }
  if (telemetry.batterySaver) {
    return {ceiling: RenderTier.TIER_2_5D, reason: '2.5D card mode is capped while battery saver is active.'}
  }
  if (telemetry.ramPressure === 'moderate' || telemetry.ramPressure === 'high') {
    return {ceiling: RenderTier.TIER_2_5D, reason: '2.5D card mode is active to ease system memory pressure.'}
  }
  if (telemetry.vramGovernorMode === 'PRESSURE' || (Number.isFinite(telemetry.vramPct) && telemetry.vramPct >= 0.75)) {
    return {ceiling: RenderTier.TIER_2_5D, reason: '2.5D card mode is active while graphics memory is under pressure.'}
  }
  return {ceiling: RenderTier.TIER_3D, reason: null}
}

function fpsLimit(avgFrameMs) {
  if (!Number.isFinite(avgFrameMs) || avgFrameMs <= 0) {
    return {ceiling: RenderTier.TIER_3D, reason: null}
  }
  if (avgFrameMs > 40) {
    return {ceiling: RenderTier.TIER_2D, reason: '2D mode is locked on right now to keep your system smooth and responsive.'}
  }
  if (avgFrameMs > 22) {
    return {ceiling: RenderTier.TIER_2_5D, reason: '2.5D card mode is active to keep frame pacing steady on this hardware.'}
  }
  return {ceiling: RenderTier.TIER_3D, reason: null}
}

export function createPerformanceGovernor({
  bootCapabilities = {},
  initialPreference = 'AUTO',
  storage = null,
  storageKey = 'troll-os-render-tier-v1',
  now = () => (globalThis.performance?.now?.() ?? Date.now()),
  stepDownMs = 3000,
  stepUpMs = 30000,
  windowMs = 5000,
  onChange = null,
} = {}) {
  const probe = probeHardwareCeiling(bootCapabilities)
  const staticCeiling = probe.ceiling
  const staticReason = probe.reason

  const stored = readStoredPreference(storage, storageKey)
  let userPreference = stored !== null ? stored : normalizeUserPreference(initialPreference)
  let hardwareCeiling = staticCeiling
  let ceilingReason = staticReason

  let telemetry = {
    vramGovernorMode: null,
    vramPct: null,
    ramPressure: null,
    batterySaver: Boolean(bootCapabilities.batterySaver),
    thermalCritical: Boolean(bootCapabilities.thermalCritical),
  }

  // Rolling frame-time window entries: { ts, ms }
  const samples = []
  let avgFrameMs = null
  let fps = null
  let pending = null // { target, rawCandidate, reason, direction: 'down' | 'up', since }
  const BOUNCE_WINDOW_MS = 60000
  const HOLD_REASON = '2.5D card mode is holding steady after repeated 3D slowdowns. Select Auto or Bring to Life to retry 3D.'
  let lastAutoPromote3dAt = null
  let fpsBounceCount = 0
  let auto3dHeld = false

  function computeState() {
    const resolved = resolveActiveTier(userPreference, hardwareCeiling, ceilingReason)
    return Object.freeze({
      userPreference: resolved.userPreference,
      hardwareCeiling: resolved.hardwareCeiling,
      staticCeiling,
      activeTier: resolved.activeTier,
      activeTierName: TIER_NAMES[resolved.activeTier],
      isManualCapped: resolved.isManualCapped,
      capReason: resolved.capReason,
      ceilingReason,
      fps: fps === null ? null : Math.round(fps * 10) / 10,
      avgFrameMs: avgFrameMs === null ? null : Math.round(avgFrameMs * 10) / 10,
      fpsBounceCount,
      auto3dHeld,
      pendingTransition: pending ? Object.freeze({target: pending.target, direction: pending.direction, since: pending.since}) : null,
    })
  }

  function snapshotChanged(prev, next) {
    return (
      prev.userPreference !== next.userPreference ||
      prev.hardwareCeiling !== next.hardwareCeiling ||
      prev.activeTier !== next.activeTier ||
      prev.isManualCapped !== next.isManualCapped ||
      prev.capReason !== next.capReason ||
      prev.ceilingReason !== next.ceilingReason ||
      prev.auto3dHeld !== next.auto3dHeld
    )
  }

  function emitIfChanged(prev) {
    const next = computeState()
    if (snapshotChanged(prev, next)) onChange?.(next)
    return next
  }

  function computeCandidate({hasEnoughFrames, forceTelemetry}) {
    let ceiling = staticCeiling
    let reason = staticReason

    const tel = telemetryLimit(telemetry)
    if (tel.ceiling < ceiling) {
      ceiling = tel.ceiling
      reason = tel.reason
    }

    if (hasEnoughFrames || (forceTelemetry && avgFrameMs !== null)) {
      const fl = fpsLimit(avgFrameMs)
      if (fl.ceiling < ceiling) {
        ceiling = fl.ceiling
        reason = fl.reason
      }
    }
    return {ceiling, reason}
  }

  function evaluateTransition(ts, {hasEnoughFrames, forceTelemetry = false}) {
    if (!Number.isFinite(ts)) return computeState()
    if (pending && ts < pending.since) pending.since = ts

    let {ceiling: candidate, reason: candidateReason} = computeCandidate({hasEnoughFrames, forceTelemetry})
    if (candidate > hardwareCeiling && auto3dHeld && hardwareCeiling < RenderTier.TIER_3D && candidate > RenderTier.TIER_2_5D) {
      candidate = RenderTier.TIER_2_5D
      candidateReason = HOLD_REASON
    }
    if (candidate === hardwareCeiling) {
      pending = null
      return computeState()
    }

    const direction = candidate < hardwareCeiling ? 'down' : 'up'
    let waitMs = stepDownMs

    if (direction === 'down') {
      if (!pending || pending.direction !== 'down') {
        pending = {target: candidate, rawCandidate: candidate, reason: candidateReason, direction: 'down', since: ts}
      } else {
        // Commit the current candidate when hysteresis expires rather than latching an isolated worse spike.
        pending.target = candidate
        pending.rawCandidate = candidate
        pending.reason = candidateReason
      }
    } else {
      const stepTarget = Math.min(candidate, hardwareCeiling + 1)
      const stepReason = (stepTarget === RenderTier.TIER_2_5D && auto3dHeld)
        ? HOLD_REASON
        : (stepTarget === staticCeiling ? staticReason : defaultCapReason(stepTarget))
      waitMs = (stepTarget === RenderTier.TIER_3D && fpsBounceCount > 0)
        ? stepUpMs * Math.min(8, 2 ** fpsBounceCount)
        : stepUpMs
      if (!pending || pending.direction !== 'up' || candidate < pending.rawCandidate) {
        pending = {target: stepTarget, rawCandidate: candidate, reason: stepReason, direction: 'up', since: ts}
      } else {
        pending.rawCandidate = candidate
        pending.target = stepTarget
        pending.reason = stepReason
      }
    }

    if (ts - pending.since >= waitMs) {
      const prev = computeState()
      const prevCeiling = hardwareCeiling
      const wasDown = pending.direction === 'down'
      const wasFpsDrop = wasDown && hasEnoughFrames && fpsLimit(avgFrameMs).ceiling <= pending.target
      hardwareCeiling = pending.target
      ceilingReason = pending.reason
      pending = null
      if (!wasDown && hardwareCeiling === RenderTier.TIER_3D) {
        lastAutoPromote3dAt = ts
      }
      if (wasDown) {
        // Clear pre-pause slow samples so stale frames cannot block step-up recovery.
        samples.length = 0
        avgFrameMs = null
        fps = null
        if (wasFpsDrop && prevCeiling === RenderTier.TIER_3D && lastAutoPromote3dAt !== null && ts - lastAutoPromote3dAt <= BOUNCE_WINDOW_MS) {
          fpsBounceCount += 1
          if (fpsBounceCount >= 2) {
            auto3dHeld = true
            if (hardwareCeiling === RenderTier.TIER_2_5D) {
              ceilingReason = HOLD_REASON
            }
          }
          lastAutoPromote3dAt = null
        }
      }
      return emitIfChanged(prev)
    }

    return computeState()
  }

  function resetSamples() {
    samples.length = 0
    avgFrameMs = null
    fps = null
    pending = null
  }

  function tick(ts = now()) {
    if (!Number.isFinite(ts)) return computeState()
    return evaluateTransition(ts, {hasEnoughFrames: samples.length >= 5, forceTelemetry: false})
  }

  function recordFrame(frameTimeMs, ts = now()) {
    if (!Number.isFinite(frameTimeMs) || frameTimeMs <= 0 || !Number.isFinite(ts)) return computeState()
    const clampedMs = Math.min(2000, Math.max(1, frameTimeMs))
    if (samples.length && ts < samples[samples.length - 1].ts) {
      if (samples[samples.length - 1].ts - ts > windowMs) {
        samples.length = 0
      } else {
        while (samples.length && samples[samples.length - 1].ts > ts) samples.pop()
      }
    }
    samples.push({ts, ms: clampedMs})
    const cutoff = ts - windowMs
    while (samples.length && samples[0].ts < cutoff) samples.shift()
    if (samples.length > 600) samples.splice(0, samples.length - 600)

    let total = 0
    for (let i = 0; i < samples.length; i++) total += samples[i].ms
    avgFrameMs = total / samples.length
    fps = 1000 / avgFrameMs

    if (hardwareCeiling === RenderTier.TIER_3D && lastAutoPromote3dAt !== null && ts - lastAutoPromote3dAt >= BOUNCE_WINDOW_MS && samples.length >= 5 && fpsLimit(avgFrameMs).ceiling === RenderTier.TIER_3D) {
      fpsBounceCount = 0
      lastAutoPromote3dAt = null
      auto3dHeld = false
    }

    return evaluateTransition(ts, {hasEnoughFrames: samples.length >= 5, forceTelemetry: false})
  }

  function updateTelemetry(partial = {}, ts = now()) {
    if (!partial || typeof partial !== 'object' || !Number.isFinite(ts)) return computeState()
    if (Object.hasOwn(partial, 'vramGovernorMode')) telemetry.vramGovernorMode = partial.vramGovernorMode ?? null
    if (Object.hasOwn(partial, 'vramPct')) telemetry.vramPct = Number.isFinite(partial.vramPct) ? partial.vramPct : null
    if (Object.hasOwn(partial, 'ramPressure')) telemetry.ramPressure = partial.ramPressure ?? null
    if (Object.hasOwn(partial, 'batterySaver')) telemetry.batterySaver = Boolean(partial.batterySaver)
    if (Object.hasOwn(partial, 'thermalCritical')) telemetry.thermalCritical = Boolean(partial.thermalCritical)

    const hasPressure = (
      telemetry.thermalCritical ||
      telemetry.batterySaver ||
      telemetry.ramPressure === 'critical' ||
      telemetry.ramPressure === 'severe' ||
      telemetry.ramPressure === 'moderate' ||
      telemetry.ramPressure === 'high' ||
      telemetry.vramGovernorMode === 'CRITICAL' ||
      telemetry.vramGovernorMode === 'PRESSURE' ||
      (Number.isFinite(telemetry.vramPct) && telemetry.vramPct >= 0.75)
    )
    return evaluateTransition(ts, {hasEnoughFrames: samples.length >= 5, forceTelemetry: hasPressure})
  }

  function setUserPreference(pref) {
    const prev = computeState()
    userPreference = normalizeUserPreference(pref)
    if (userPreference === 'AUTO' || userPreference === RenderTier.TIER_3D) {
      const wasHeld = auto3dHeld
      fpsBounceCount = 0
      auto3dHeld = false
      lastAutoPromote3dAt = null
      if (wasHeld && ceilingReason === HOLD_REASON) {
        ceilingReason = hardwareCeiling === staticCeiling ? staticReason : defaultCapReason(hardwareCeiling)
      }
    }
    savePreference(storage, storageKey, userPreference)
    return emitIfChanged(prev)
  }

  function canSelectTier(tier) {
    const normalized = normalizeUserPreference(tier)
    if (normalized === 'AUTO') return true
    return normalized <= hardwareCeiling
  }

  function getState() {
    return computeState()
  }

  return {
    recordFrame,
    updateTelemetry,
    setUserPreference,
    canSelectTier,
    resetSamples,
    tick,
    getState,
  }
}
