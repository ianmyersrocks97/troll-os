import { RhythmCastBuffer, SpellMasteryTracker, compileSpell } from './spell_compiler.js'

/**
 * Curated combinatorial stress deck (26 spells) exercising:
 * - All 8 named compounds (LAVA, COLD_AIR, HOT_AIR, ELECTRIC_AIR, THERMAL_STEAM,
 *   CONDUCTIVE_SURGE, PERMAFROST, PLASMA)
 * - Multi-element procedural hybrids (3-element & 4-element)
 * - All 5 tiers (T1_SNAP -> T5_DOMAIN)
 * - All 6 voxel_op actions (NONE, PLACE_BLOCK, CARVE_CYLINDER, CARVE_SPHERE, MELT, FREEZE)
 * - Pop-culture archetype formulas + deliberate FIZZLE_TOO_SLOW cadence test
 */
export const PRESSURE_TEST_SPELLS = Object.freeze([
  { label: 'Ember Flick (T1)', tokens: ['FIRE', 'BOLT', 'T1_SNAP'] },
  { label: 'Flame Lance (T2)', tokens: ['FIRE', 'BOLT', 'T2_PIERCE'] },
  { label: 'Chain Lightning (T3)', tokens: ['LIGHTNING', 'BOLT', 'T3_CHAIN'] },
  { label: 'Lava Block (EARTH+FIRE)', tokens: ['EARTH', 'FIRE', 'BLOCK', 'T4_BURST'] },
  { label: 'Solar Torrent (T5)', tokens: ['FIRE', 'BEAM', 'T5_DOMAIN'] },
  { label: 'Freeze Breath (COLD_AIR)', tokens: ['WIND', 'ICE', 'BEAM', 'T4_BURST'] },
  { label: 'Hot Air Blast (HOT_AIR)', tokens: ['FIRE', 'WIND', 'WAVE', 'T3_CHAIN'] },
  { label: 'Electric Air Storm (ELECTRIC_AIR)', tokens: ['LIGHTNING', 'WIND', 'ZONE', 'T4_BURST'] },
  { label: 'Thermal Steam Flash (THERMAL_STEAM)', tokens: ['FIRE', 'ICE', 'SPHERE', 'ILLUSION_FLASH', 'T2_PIERCE'] },
  { label: 'Conductive Surge (CONDUCTIVE_SURGE)', tokens: ['LIGHTNING', 'WATER', 'WAVE', 'T3_CHAIN'] },
  { label: 'Permafrost Wall (PERMAFROST)', tokens: ['EARTH', 'ICE', 'BLOCK', 'PROTECT_WALL', 'T4_BURST'] },
  { label: 'Plasma Cannon (PLASMA)', tokens: ['FIRE', 'LIGHTNING', 'BEAM', 'T5_DOMAIN'] },
  { label: 'Wind Palm Orb (Rasengan-like)', tokens: ['WIND', 'SPHERE', 'COAT', 'T4_BURST'] },
  { label: 'Lightning Thrust (Chidori-like)', tokens: ['LIGHTNING', 'COAT', 'MOVE_DASH', 'T2_PIERCE'] },
  { label: 'Shadow Clone Summon', tokens: ['FORCE', 'SUMMON', 'ILLUSION_CLONE', 'T3_CHAIN'] },
  { label: 'Earth Pillar Launch', tokens: ['EARTH', 'BLOCK', 'MOVE_LAUNCH', 'T2_PIERCE'] },
  { label: 'Crescent Wave (Getsuga-like)', tokens: ['FORCE', 'WAVE', 'T2_PIERCE'] },
  { label: 'Flash Step Mirage', tokens: ['WIND', 'FORCE', 'MOVE_BLINK', 'ILLUSION_CLONE', 'T1_SNAP'] },
  { label: 'Hard-Light Dome', tokens: ['FORCE', 'BLOCK', 'PROTECT_DOME', 'T4_BURST'] },
  { label: 'Ice Slide Glide', tokens: ['ICE', 'BLOCK', 'MOVE_GLIDE', 'T2_PIERCE'] },
  { label: 'Tri-Elemental Hybrid Nova', tokens: ['FIRE', 'WIND', 'LIGHTNING', 'ZONE', 'T4_BURST'] },
  { label: 'Quad-Elemental Cataclysm', tokens: ['FIRE', 'ICE', 'EARTH', 'LIGHTNING', 'BEAM', 'T5_DOMAIN'] },
  { label: 'Void Veil Decoy', tokens: ['FORCE', 'ILLUSION_CLONE', 'ILLUSION_CLOAK', 'T2_PIERCE'] },
  { label: 'Tectonic Rift Domain', tokens: ['EARTH', 'FORCE', 'BEAM', 'ILLUSION_DOMAIN', 'T5_DOMAIN'] },
  { label: 'Magma Surge (MELT)', tokens: ['EARTH', 'FIRE', 'ZONE', 'T3_CHAIN'] },
  { label: 'Glacier Shatter (FREEZE)', tokens: ['ICE', 'WAVE', 'T3_CHAIN'] },
])

/**
 * Executes a full combinatorial spell pressure test through AbilityManager +
 * RhythmCastBuffer + EscalationGovernor and computes PASS/FAIL dynamically
 * from enforced runtime caps, fizzle checks, and memory bounds.
 */
export function runSpellPressureTest({
  abilityManager,
  mastery = new SpellMasteryTracker(),
  rounds = 1,
  vramParticleCap = 400,
  stepFrameFn = null,
} = {}) {
  const buffer = new RhythmCastBuffer(mastery)
  const compoundsSeen = new Set()
  const voxelOpsSeen = new Set()
  const tiersSeen = new Set()
  const executed = []
  const violations = []

  const initialManifestCount = abilityManager?.manifestCount ?? 0
  let maxActiveEmitters = 0
  let maxActiveShaders = 0
  let maxActiveParticles = 0
  let fizzlesVerified = 0

  // 1. Deliberately verify FIZZLE_TOO_SLOW guard
  buffer.pushToken({ token: 'FIRE', source: 'MEDIAPIPE', timestampMs: 1000, confidence: 0.95 })
  const fizzleRes = buffer.pushToken({ token: 'BEAM', source: 'MEDIAPIPE', timestampMs: 2500, confidence: 0.95 })
  if (fizzleRes?.status === 'FIZZLE_TOO_SLOW') {
    fizzlesVerified += 1
  } else {
    violations.push(`Expected FIZZLE_TOO_SLOW, got ${fizzleRes?.status}`)
  }

  // 2. Compile & fire the full combinatorial deck through RhythmCastBuffer -> AbilityManager
  let clockMs = 5000
  const totalRounds = Math.max(1, rounds)
  for (let round = 0; round < totalRounds; round += 1) {
    for (const entry of PRESSURE_TEST_SPELLS) {
      for (const token of entry.tokens) {
        buffer.pushToken({
          token,
          source: 'MEDIAPIPE',
          timestampMs: clockMs,
          confidence: 0.95,
        })
        clockMs += 410
      }
      const cast = buffer.releaseCast(clockMs, { vramParticleCap })
      clockMs += 500

      if (!cast || cast.status !== 'CAST_READY') {
        violations.push(`Spell cast failed: ${entry.label} (${cast?.status})`)
        continue
      }

      const spell = cast.spell
      compoundsSeen.add(spell.composition.compound_state)
      voxelOpsSeen.add(spell.voxel_op.action)
      tiersSeen.add(spell.composition.tier)

      let runtimeResult = null
      if (abilityManager && typeof abilityManager.triggerCompiledSpell === 'function') {
        runtimeResult = abilityManager.triggerCompiledSpell(spell, { bypassCooldown: true })
        if (!runtimeResult.ok) {
          violations.push(`AbilityManager rejected ${spell.spell_id}: ${runtimeResult.reason}`)
        }
        if (typeof stepFrameFn === 'function') {
          stepFrameFn(0.032)
        } else {
          abilityManager.update(0.032)
        }

        const activeEmitters = abilityManager.effekseerBridge?.activeEmitterCount ?? 0
        const activeShaders = abilityManager.shaderRegistry?.activeCount ?? 0
        const activeParticles = abilityManager.effekseerBridge?.activeParticleCount ?? 0
        const emitterCap = abilityManager.governor?.maxConcurrentEmitters ?? 8
        const shaderCap = abilityManager.governor?.maxConcurrentUltimates ?? 2

        maxActiveEmitters = Math.max(maxActiveEmitters, activeEmitters)
        maxActiveShaders = Math.max(maxActiveShaders, activeShaders)
        maxActiveParticles = Math.max(maxActiveParticles, activeParticles)

        if (activeEmitters > emitterCap) {
          violations.push(`Emitter cap exceeded: ${activeEmitters} > ${emitterCap}`)
        }
        if (activeShaders > shaderCap) {
          violations.push(`Ultimate shader cap exceeded: ${activeShaders} > ${shaderCap}`)
        }
        if (activeParticles > vramParticleCap) {
          violations.push(`VRAM particle cap exceeded: ${activeParticles} > ${vramParticleCap}`)
        }
      }

      executed.push({
        label: entry.label,
        spellId: spell.spell_id,
        compound: spell.composition.compound_state,
        tier: spell.composition.tier,
        voxelOp: spell.voxel_op.action,
        maxParticles: spell.vfx_threejs.max_particles,
        rhythmBonus: spell.mechanics.rhythm_bonus_multiplier,
        masteryLevel: cast.masteryLevel,
        runtimeOk: runtimeResult ? runtimeResult.ok : true,
      })
    }
  }

  // 3. Verify collection bounds & HUD non-pollution
  if (abilityManager) {
    if (abilityManager.manifestCount !== initialManifestCount) {
      violations.push(`Manifest registry polluted: ${abilityManager.manifestCount} != ${initialManifestCount}`)
    }
    if (abilityManager.dynamicCacheSize > abilityManager.maxDynamicAbilities) {
      violations.push(`Dynamic spell cache exceeded bound: ${abilityManager.dynamicCacheSize} > ${abilityManager.maxDynamicAbilities}`)
    }
    const hudCooldowns = abilityManager.spriteLayer?.cooldownEntryCount ?? 0
    if (hudCooldowns > initialManifestCount) {
      violations.push(`HUD cooldown strip polluted: ${hudCooldowns} > ${initialManifestCount}`)
    }
  }

  const expectedTotal = PRESSURE_TEST_SPELLS.length * totalRounds
  if (executed.length !== expectedTotal) {
    violations.push(`Expected ${expectedTotal} executed spells, got ${executed.length}`)
  }

  const particleCapRespected = maxActiveParticles <= vramParticleCap && executed.every(e => e.maxParticles <= vramParticleCap)
  const ok = violations.length === 0 && particleCapRespected && fizzlesVerified >= 1

  return {
    status: ok ? 'PASS' : 'FAIL',
    violations,
    totalSpellsCompiled: executed.length,
    uniqueCompounds: Array.from(compoundsSeen).sort(),
    voxelOpsExercised: Array.from(voxelOpsSeen).sort(),
    tiersExercised: Array.from(tiersSeen).sort((a, b) => a - b),
    fizzlesVerified,
    maxActiveEmitters,
    maxActiveShaders,
    maxActiveParticles,
    particleCapRespected,
    manifestCount: abilityManager?.manifestCount ?? 0,
    dynamicCacheSize: abilityManager?.dynamicCacheSize ?? 0,
    hudCooldownEntries: abilityManager?.spriteLayer?.cooldownEntryCount ?? 0,
    executed,
  }
}

export function previewCompiledSpell(tokens) {
  return compileSpell(tokens, 1.15, tokens.length * 400)
}
