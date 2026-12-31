import test from 'node:test'
import assert from 'node:assert/strict'
import {
  RenderTier,
  TIER_NAMES,
  normalizeUserPreference,
  probeHardwareCeiling,
  resolveActiveTier,
  createPerformanceGovernor,
} from '../src/world/sandbox/performance-governor.js'

function memStorage(initial = {}) {
  const map = new Map(Object.entries(initial))
  return {
    getItem: k => (map.has(k) ? map.get(k) : null),
    setItem: (k, v) => { map.set(k, String(v)) },
    raw: map,
  }
}

test('resolveActiveTier enforces AUTO, free downgrade, and capped manual upgrades', () => {
  const auto3d = resolveActiveTier('AUTO', RenderTier.TIER_3D)
  assert.deepEqual(auto3d, {
    userPreference: 'AUTO',
    hardwareCeiling: RenderTier.TIER_3D,
    activeTier: RenderTier.TIER_3D,
    isManualCapped: false,
    capReason: null,
  })

  // Downgrading is always allowed.
  const down = resolveActiveTier(RenderTier.TIER_2D, RenderTier.TIER_3D)
  assert.equal(down.activeTier, RenderTier.TIER_2D)
  assert.equal(down.isManualCapped, false)
  assert.equal(down.capReason, null)

  // Upgrading above ceiling is clamped with plain-English reason.
  const capped = resolveActiveTier(RenderTier.TIER_3D, RenderTier.TIER_2D, '2D locked for low memory.')
  assert.equal(capped.userPreference, RenderTier.TIER_3D)
  assert.equal(capped.hardwareCeiling, RenderTier.TIER_2D)
  assert.equal(capped.activeTier, RenderTier.TIER_2D)
  assert.equal(capped.isManualCapped, true)
  assert.equal(capped.capReason, '2D locked for low memory.')

  const cappedMid = resolveActiveTier(RenderTier.TIER_3D, RenderTier.TIER_2_5D)
  assert.equal(cappedMid.activeTier, RenderTier.TIER_2_5D)
  assert.equal(cappedMid.isManualCapped, true)
  assert.match(cappedMid.capReason, /2\.5D/)

  assert.equal(normalizeUserPreference('2.5d'), RenderTier.TIER_2_5D)
  assert.equal(normalizeUserPreference('bogus'), 'AUTO')
  assert.equal(TIER_NAMES[RenderTier.TIER_2_5D], '2.5D')
})

test('probeHardwareCeiling classifies boot-time capabilities accurately', () => {
  assert.equal(probeHardwareCeiling({webgl2: false}).ceiling, RenderTier.TIER_2D)
  assert.equal(probeHardwareCeiling({isSoftwareRenderer: true}).ceiling, RenderTier.TIER_2D)
  assert.equal(probeHardwareCeiling({hasFloatColor: false}).ceiling, RenderTier.TIER_2D)
  assert.equal(probeHardwareCeiling({maxDrawBuffers: 2}).ceiling, RenderTier.TIER_2D)
  assert.equal(probeHardwareCeiling({maxColorAttachments: 2}).ceiling, RenderTier.TIER_2D)
  assert.equal(probeHardwareCeiling({thermalCritical: true}).ceiling, RenderTier.TIER_2D)
  assert.equal(probeHardwareCeiling({deviceMemoryGb: 2}).ceiling, RenderTier.TIER_2D)
  assert.equal(probeHardwareCeiling({vramTotalGb: 1}).ceiling, RenderTier.TIER_2D)

  assert.equal(probeHardwareCeiling({lean: true}).ceiling, RenderTier.TIER_2_5D)
  assert.equal(probeHardwareCeiling({batterySaver: true}).ceiling, RenderTier.TIER_2_5D)
  assert.equal(probeHardwareCeiling({deviceMemoryGb: 6}).ceiling, RenderTier.TIER_2_5D)
  assert.equal(probeHardwareCeiling({vramTotalGb: 2}).ceiling, RenderTier.TIER_2_5D)

  assert.equal(probeHardwareCeiling({webgl2: true, deviceMemoryGb: 16, vramTotalGb: 8}).ceiling, RenderTier.TIER_3D)
  assert.equal(probeHardwareCeiling({webgl2: true, deviceMemoryGb: 16, vramTotalGb: 8}).reason, null)
})

test('asymmetric hysteresis steps down at 3000ms and steps up only after 30000ms', () => {
  let clock = 0
  const events = []
  const gov = createPerformanceGovernor({
    bootCapabilities: {webgl2: true, deviceMemoryGb: 16, vramTotalGb: 8},
    initialPreference: RenderTier.TIER_3D,
    now: () => clock,
    onChange: st => events.push(st),
  })

  // Warm up with 60 FPS frames.
  for (let i = 0; i < 10; i++) {
    clock += 16
    gov.recordFrame(16, clock)
  }
  assert.equal(gov.getState().hardwareCeiling, RenderTier.TIER_3D)

  // Drop to ~18 FPS (55ms frame time) -> candidate TIER_2D.
  const dropStart = clock
  // Feed enough 55ms frames to pull 5s average above 40ms.
  for (let i = 0; i < 60; i++) {
    clock += 50
    if (clock - dropStart >= 2900) break
    gov.recordFrame(55, clock)
  }
  // Just before 3000ms from when candidate turned < TIER_3D, must not have jumped before 3000ms.
  assert.ok(events.length === 0 || events[events.length - 1].hardwareCeiling >= RenderTier.TIER_2D)

  // Continue feeding 55ms frames past 3000ms.
  while (clock - dropStart < 4500) {
    clock += 50
    gov.recordFrame(55, clock)
  }
  assert.equal(gov.getState().hardwareCeiling, RenderTier.TIER_2D)
  assert.equal(gov.getState().activeTier, RenderTier.TIER_2D)
  assert.equal(gov.getState().isManualCapped, true)
  assert.equal(gov.canSelectTier(RenderTier.TIER_3D), false)
  assert.equal(gov.canSelectTier(RenderTier.TIER_2_5D), false)
  assert.equal(gov.canSelectTier(RenderTier.TIER_2D), true)

  // Recover to 60 FPS (16ms frames): must NOT step up before 30000ms.
  const recoverStart = clock
  for (let i = 0; i < 200; i++) {
    clock += 100
    if (clock - recoverStart >= 29000) break
    gov.recordFrame(16, clock)
  }
  // Pull rolling 5s window clean well before 30s, still must stay capped until 30s pass.
  assert.equal(gov.getState().hardwareCeiling, RenderTier.TIER_2D)

  // Advance past 35000ms of steady 16ms frames: monotonic promotion moves 2D -> 2.5D first.
  while (clock - recoverStart < 42000) {
    clock += 200
    gov.recordFrame(16, clock)
  }
  assert.equal(gov.getState().hardwareCeiling, RenderTier.TIER_2_5D)
  // Another 30000ms of steady 16ms frames promotes 2.5D -> 3D.
  while (clock - recoverStart < 75000) {
    clock += 200
    gov.recordFrame(16, clock)
  }
  assert.equal(gov.getState().hardwareCeiling, RenderTier.TIER_3D)
  assert.equal(gov.getState().activeTier, RenderTier.TIER_3D)
  assert.equal(gov.getState().isManualCapped, false)
})

test('single recovery resets pending step-down, and single drop resets pending step-up', () => {
  let clock = 0
  const gov = createPerformanceGovernor({
    bootCapabilities: {webgl2: true, deviceMemoryGb: 16},
    initialPreference: 'AUTO',
    now: () => clock,
    stepDownMs: 3000,
    stepUpMs: 30000,
  })

  // Seed 2s of slow frames (below 3s step-down).
  gov.updateTelemetry({vramGovernorMode: 'CRITICAL'}, 0)
  gov.updateTelemetry({vramGovernorMode: 'CRITICAL'}, 2500)
  assert.equal(gov.getState().hardwareCeiling, RenderTier.TIER_3D)
  // Clear pressure before 3s -> timer cancels.
  gov.updateTelemetry({vramGovernorMode: 'NORMAL'}, 2600)
  gov.updateTelemetry({vramGovernorMode: 'NORMAL'}, 5000)
  assert.equal(gov.getState().hardwareCeiling, RenderTier.TIER_3D)

  // Sustained CRITICAL >= 3s steps down to TIER_2D.
  gov.updateTelemetry({vramGovernorMode: 'CRITICAL'}, 6000)
  gov.updateTelemetry({vramGovernorMode: 'CRITICAL'}, 9100)
  assert.equal(gov.getState().hardwareCeiling, RenderTier.TIER_2D)

  // Start recovery at 10000, interrupt at 35000 (< 30s).
  gov.updateTelemetry({vramGovernorMode: 'NORMAL'}, 10000)
  gov.updateTelemetry({vramGovernorMode: 'NORMAL'}, 35000)
  assert.equal(gov.getState().hardwareCeiling, RenderTier.TIER_2D)
  gov.updateTelemetry({vramGovernorMode: 'PRESSURE'}, 35500)
  gov.updateTelemetry({vramGovernorMode: 'NORMAL'}, 36000)
  gov.updateTelemetry({vramGovernorMode: 'NORMAL'}, 60000)
  assert.equal(gov.getState().hardwareCeiling, RenderTier.TIER_2D)
  gov.updateTelemetry({vramGovernorMode: 'NORMAL'}, 66100)
  assert.equal(gov.getState().hardwareCeiling, RenderTier.TIER_2_5D)
  gov.updateTelemetry({vramGovernorMode: 'NORMAL'}, 66200)
  gov.updateTelemetry({vramGovernorMode: 'NORMAL'}, 96300)
  assert.equal(gov.getState().hardwareCeiling, RenderTier.TIER_3D)
})

test('live telemetry never exceeds static boot ceiling and corrupt storage fails closed to AUTO', () => {
  const storage = memStorage({'troll-os-render-tier-v1': '{not-valid-json'})
  const gov = createPerformanceGovernor({
    bootCapabilities: {webgl2: true, lean: true},
    storage,
    stepUpMs: 1000,
    stepDownMs: 1000,
  })
  assert.equal(gov.getState().userPreference, 'AUTO')
  assert.equal(gov.getState().staticCeiling, RenderTier.TIER_2_5D)
  assert.equal(gov.getState().hardwareCeiling, RenderTier.TIER_2_5D)

  gov.recordFrame(10, 0)
  gov.recordFrame(10, 100)
  gov.recordFrame(10, 200)
  gov.recordFrame(10, 300)
  gov.recordFrame(10, 400)
  gov.recordFrame(10, 5000)
  assert.equal(gov.getState().hardwareCeiling, RenderTier.TIER_2_5D)

  const capped = gov.setUserPreference(RenderTier.TIER_3D)
  assert.equal(capped.isManualCapped, true)
  assert.equal(capped.activeTier, RenderTier.TIER_2_5D)
  assert.equal(storage.getItem('troll-os-render-tier-v1'), '2')
})

test('60-second low-spec integrated GPU stress test steps down 3D -> 2.5D -> 2D and enforces cap lock', () => {
  let clock = 0
  const gov = createPerformanceGovernor({
    bootCapabilities: {webgl2: true, lean: false, deviceMemoryGb: 8, vramTotalGb: 4},
    initialPreference: RenderTier.TIER_3D,
    now: () => clock,
    stepDownMs: 3000,
    stepUpMs: 30000,
  })
  const seen = []
  // 0-10s: steady 55 FPS (18ms) -> stays TIER_3D.
  for (let i = 0; i < 100; i++) {
    clock += 100
    seen.push(gov.recordFrame(18, clock).activeTier)
  }
  assert.equal(gov.getState().activeTier, RenderTier.TIER_3D)

  // 10-25s: integrated GPU load (~32 FPS, 31ms) -> steps down to TIER_2_5D and locks 3D.
  for (let i = 0; i < 150; i++) {
    clock += 100
    gov.recordFrame(31, clock)
  }
  assert.equal(gov.getState().hardwareCeiling, RenderTier.TIER_2_5D)
  assert.equal(gov.getState().isManualCapped, true)
  assert.equal(gov.canSelectTier(RenderTier.TIER_3D), false)
  assert.equal(gov.canSelectTier(RenderTier.TIER_2_5D), true)

  // 25-45s: thermal/memory spike (~18 FPS, 55ms) -> steps down to TIER_2D and locks 2.5D + 3D.
  for (let i = 0; i < 200; i++) {
    clock += 100
    gov.recordFrame(55, clock)
  }
  assert.equal(gov.getState().hardwareCeiling, RenderTier.TIER_2D)
  assert.equal(gov.getState().activeTier, RenderTier.TIER_2D)
  assert.equal(gov.canSelectTier(RenderTier.TIER_2_5D), false)
  assert.equal(gov.canSelectTier(RenderTier.TIER_3D), false)
  assert.equal(gov.canSelectTier(RenderTier.TIER_2D), true)

  // 45-60s: user clicks 3D repeatedly, stays locked at TIER_2D.
  for (let i = 0; i < 150; i++) {
    clock += 100
    gov.recordFrame(50, clock)
    if (i % 30 === 0) assert.equal(gov.setUserPreference(RenderTier.TIER_3D).activeTier, RenderTier.TIER_2D)
  }
  assert.equal(gov.getState().isManualCapped, true)
  assert.match(gov.getState().capReason, /2D/)
  assert.ok(clock >= 60000)
})
