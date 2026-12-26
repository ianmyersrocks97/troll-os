import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import * as THREE from 'three'
import { describe, it, expect, vi } from 'vitest'
import {
  NAMED_COMPOUNDS,
  RhythmCastBuffer,
  SpellMasteryTracker,
  compileSpell,
  compiledSpellToAbility,
} from '../src/magic/spell_compiler.js'
import { castSpokenPhrase, mapMediaPipePose, matchGrimoirePhrase, parseSpokenSpell } from '../src/magic/code_as_magic.js'
import { compileNaturalLanguagePower, toNativeGrimoireSpell } from '../src/magic/prompt_compiler.js'
import { StageChoreographyRenderer } from '../src/abilities/StageChoreographyRenderer.js'
import { PRESSURE_TEST_SPELLS, runSpellPressureTest } from '../src/magic/pressure_test.js'
import { EffekseerBridge } from '../src/abilities/EffekseerBridge.js'
import { ShaderVFXRegistry } from '../src/abilities/ShaderVFXRegistry.js'
import { MotionController, createDummyHeroRig } from '../src/abilities/MotionController.js'
import { SpriteFXLayer } from '../src/abilities/SpriteFXLayer.js'
import { AbilityManager } from '../src/abilities/AbilityManager.js'
import { EscalationGovernor } from '../src/perf/EscalationGovernor.js'

const sandboxRoot = resolve(import.meta.dirname, '..', '..')
const realManifest = JSON.parse(readFileSync(resolve(sandboxRoot, 'assets/manifests/abilities.json'), 'utf8'))
const grimoire = JSON.parse(readFileSync(resolve(sandboxRoot, 'assets/spells/starter_grimoire.json'), 'utf8'))

function makeMockRenderer() {
  return {
    autoClear: true,
    _target: null,
    resetState: vi.fn(),
    getContext: vi.fn(() => null),
    getRenderTarget: vi.fn(function () {
      return this._target
    }),
    setRenderTarget: vi.fn(function (rt) {
      this._target = rt
    }),
    clear: vi.fn(),
    render: vi.fn(),
  }
}

describe('Unrestricted Modular Spell Compiler', () => {
  it('compiles all 8 named compounds, all 16 Grimoire token lists (including T5_SUSTAINED), and avoids ID collisions', () => {
    for (const [pairKey, expected] of Object.entries(NAMED_COMPOUNDS)) {
      const elements = pairKey.split('+')
      const spell = compileSpell([...elements, 'SPHERE', 'T4_BURST'])
      expect(spell.composition.compound_state).toBe(expected.name)
      expect(spell.vfx_threejs.primary_color).toBe(expected.colorHex)
      expect(spell.mechanics.status_effects).toContain(expected.bonusStatus)
      expect(spell.vfx_threejs.max_particles).toBeLessThanOrEqual(400)
    }

    // All 16 Grimoire spells must compile cleanly (including Solar Torrent T5_SUSTAINED)
    expect(grimoire.spells.length).toBe(16)
    for (const entry of grimoire.spells) {
      const compiled = compileSpell(entry.grammar_tokens)
      expect(compiled.composition.tier).toBe(entry.composition.tier)
    }

    // 7-element spells of different tiers and different utilities must NEVER collide on spell_id
    const all7T1 = compileSpell(['FIRE', 'WATER', 'ICE', 'EARTH', 'WIND', 'LIGHTNING', 'FORCE', 'BOLT', 'T1_SNAP'])
    const all7T5 = compileSpell(['FIRE', 'WATER', 'ICE', 'EARTH', 'WIND', 'LIGHTNING', 'FORCE', 'BOLT', 'T5_DOMAIN'])
    const shieldSpell = compileSpell(['FORCE', 'BLOCK', 'PROTECT_SHIELD', 'T2_PIERCE'])
    const domeSpell = compileSpell(['FORCE', 'BLOCK', 'PROTECT_DOME', 'T2_PIERCE'])
    expect(all7T1.spell_id).not.toBe(all7T5.spell_id)
    expect(shieldSpell.spell_id).not.toBe(domeSpell.spell_id)
  })

  it('rejects empty or unknown tokens cleanly', () => {
    expect(() => compileSpell([])).toThrow()
    expect(() => compileSpell(['PLUTONIUM', 'BOLT'])).toThrow(/Invalid spell token/)
  })

  it('deals exact declared total damage across complete timelines (including 0-damage wards and DPS beams)', async () => {
    async function measureTotalDamage(spell) {
      let total = 0
      const renderer = makeMockRenderer()
      const scene = new THREE.Scene()
      const bridge = new EffekseerBridge(renderer, scene)
      await bridge.init()
      const manager = new AbilityManager({
        effekseerBridge: bridge,
        shaderRegistry: new ShaderVFXRegistry(renderer, { fetchImpl: null }),
        motionController: new MotionController(createDummyHeroRig(), { loader: {} }),
        spriteLayer: new SpriteFXLayer(null, { fetchImpl: null }),
        governor: new EscalationGovernor(),
        onHitTick: h => {
          total += h.damage
        },
      })
      const adapted = compiledSpellToAbility(spell)
      manager.triggerCompiledSpell(spell, { bypassCooldown: true })
      const steps = Math.ceil((adapted.durationMs + 500) / 50)
      for (let i = 0; i < steps; i += 1) manager.update(0.05)
      return { total, adapted }
    }

    // T1 snap compiled spell
    const snap = compileSpell(['FIRE', 'BOLT', 'T1_SNAP'])
    expect((await measureTotalDamage(snap)).total).toBe(snap.mechanics.base_damage)

    // T5 beam compiled spell
    const beam = compileSpell(['FIRE', 'BEAM', 'T5_DOMAIN'])
    expect((await measureTotalDamage(beam)).total).toBe(beam.mechanics.base_damage)

    // Solar Torrent (damage_per_sec: 45 over durationMs)
    const solar = grimoire.spells.find(s => s.spell_id === 'fire_beam_t5_solar_torrent')
    const solarRes = await measureTotalDamage(solar)
    expect(solarRes.total).toBe(Math.round(solar.mechanics.damage_per_sec * (solarRes.adapted.durationMs / 1000)))

    // Zero-damage protective spell (e.g. Lantern Construct / Hard-Light Dome)
    const zeroSpell = grimoire.spells.find(s => (s.mechanics.base_damage ?? 1) === 0)
    expect(zeroSpell).toBeDefined()
    expect((await measureTotalDamage(zeroSpell)).total).toBe(0)
  })
})

describe('RhythmCastBuffer, Code-as-Magic, Grimoire voice matching & prototype safety', () => {
  it('enforces rhythm deadlines, voice latency compensation, debounce, and mastery 0->3', () => {
    const mastery = new SpellMasteryTracker()
    const buf = new RhythmCastBuffer(mastery)

    expect(buf.pushToken({ token: 'FIRE', source: 'MEDIAPIPE', timestampMs: 1000, confidence: 0.4 })).toBeNull()
    expect(buf.pushToken({ token: 'FIRE', source: 'MEDIAPIPE', timestampMs: 1000, confidence: 0.95 }).status).toBe('TOKEN_ACCEPTED')
    expect(buf.pushToken({ token: 'FIRE', source: 'MEDIAPIPE', timestampMs: 1050, confidence: 0.95 })).toBeNull()
    expect(buf.pushToken({ token: 'BEAM', source: 'VOICE', timestampMs: 1800, confidence: 0.9 }).status).toBe('TOKEN_ACCEPTED')

    const cast = buf.releaseCast(1950)
    expect(cast.status).toBe('CAST_READY')
    expect(cast.masteryLevel).toBe(1)

    buf.pushToken({ token: 'ICE', source: 'MEDIAPIPE', timestampMs: 5000, confidence: 0.95 })
    const fizzle = buf.tick(5900)
    expect(fizzle.status).toBe('FIZZLE_TOO_SLOW')
    expect(fizzle.failedSequence).toEqual(['ICE'])

    for (let i = 0; i < 15; i += 1) mastery.recordSuccess('FIRE>BEAM')
    expect(mastery.getMasteryLevel('FIRE>BEAM')).toBe(3)
  })

  it('matches all Grimoire voice phrases, aligns veil/pose, and resists prototype lookup ("ignis constructor")', () => {
    // Prototype-lookup safety: "ignis constructor" must NOT throw or poison buffer
    expect(parseSpokenSpell('ignis constructor')).toEqual(['FIRE'])
    const buf = new RhythmCastBuffer(new SpellMasteryTracker())
    const safe = castSpokenPhrase(buf, 'ignis constructor')
    expect(safe.status).toBe('CAST_READY')
    expect(buf.sequence).toEqual([])

    // Voice & MediaPipe pose agree on ILLUSION_CLOAK
    expect(parseSpokenSpell('veil')).toEqual(['ILLUSION_CLOAK'])
    expect(mapMediaPipePose('TWO_FINGERS_EYES')).toBe('ILLUSION_CLOAK')

    // Every voice_phrase in starter_grimoire.json resolves cleanly to its exact Grimoire spell
    for (const spell of grimoire.spells) {
      for (const phrase of spell.triggers.voice_phrases) {
        const matched = matchGrimoirePhrase(phrase, grimoire.spells)
        expect(matched?.spell_id).toBe(spell.spell_id)
        const cast = castSpokenPhrase(buf, phrase, { grimoireSpells: grimoire.spells })
        expect(cast.status).toBe('CAST_READY')
        expect(cast.spell.spell_id).toBe(spell.spell_id)
      }
    }

    // Long 9-word phrase compiles cleanly without fizzling (stepMs=380 <= minInterSignMs=420)
    const longCast = castSpokenPhrase(buf, 'fire water ice earth wind lightning force beam realm')
    expect(longCast.status).toBe('CAST_READY')
    expect(longCast.spell.grammar_tokens.length).toBe(9)
  })
})

describe('MotionController shared .glb clip cache bound (R2-1)', () => {
  it('keeps cachedClipCount bounded at <= 21 through 60+ distinct T2 casts sharing one .glb clip', async () => {
    const renderer = makeMockRenderer()
    const scene = new THREE.Scene()
    const rig = createDummyHeroRig()
    const bridge = new EffekseerBridge(renderer, scene, { vramParticleCap: 400 })
    await bridge.init()

    // Stub GLTFLoader returning ONE shared AnimationClip per clip URL (just like real .glb files!)
    const clipPool = new Map()
    const sharedLoader = {
      async loadAsync(url) {
        if (!clipPool.has(url)) {
          clipPool.set(url, new THREE.AnimationClip(`shared_${url}`, 1.2, [
            new THREE.VectorKeyframeTrack('Hips.position', [0, 0.6, 1.2], [0, 0.95, 0, 0, 1.2, 0, 0, 0.95, 0]),
          ]))
        }
        return { animations: [clipPool.get(url)] }
      },
    }

    const motion = new MotionController(rig, { loader: sharedLoader })
    const manager = new AbilityManager({
      effekseerBridge: bridge,
      shaderRegistry: new ShaderVFXRegistry(renderer, { fetchImpl: null }),
      motionController: motion,
      spriteLayer: new SpriteFXLayer(null, { fetchImpl: null }),
      governor: new EscalationGovernor(),
      maxDynamicAbilities: 16,
    })
    await manager.loadManifest(realManifest)

    // Cast 60 distinct Tier-2 spells all sharing /assets/animations/elemental_fireball.glb
    const elements = ['FIRE', 'WATER', 'ICE', 'EARTH', 'WIND', 'LIGHTNING', 'FORCE']
    const utilities = [
      'PROTECT_SHIELD',
      'PROTECT_WALL',
      'PROTECT_DOME',
      'MOVE_DASH',
      'MOVE_BLINK',
      'MOVE_LAUNCH',
      'MOVE_GLIDE',
      'ILLUSION_CLONE',
      'ILLUSION_CLOAK',
    ]
    let casts = 0
    for (const el of elements) {
      for (const util of utilities) {
        if (casts >= 60) break
        const sp = compileSpell([el, 'BOLT', util, 'T2_PIERCE'])
        const res = manager.triggerCompiledSpell(sp, { bypassCooldown: true })
        expect(res.ok).toBe(true)
        casts += 1
      }
    }
    expect(casts).toBe(60)
    // 1 idle + 4 manifest + <= 16 dynamic LRU = <= 21
    expect(motion.cachedClipCount).toBeLessThanOrEqual(21)
    expect(manager.dynamicCacheSize).toBeLessThanOrEqual(16)
  })
})

describe('Generic Natural-Language Multi-Stage Power Compiler & Choreography', () => {
  it('compiles diverse prompts accurately (B6, N1, N5) without special-casing', () => {
    // Non-string rejected cleanly (N5)
    expect(() => compileNaturalLanguagePower({})).toThrow(TypeError)
    expect(() => compileNaturalLanguagePower(null)).toThrow(TypeError)

    const p1 = compileNaturalLanguagePower(
      'I want a power that summons pedals around me and then becomes large standing Katana blades. that then turn into millions of cherry blossom petals that are razor sharp and slice everything to pieces and in the direct front of me.',
    )
    expect(p1.choreography.stages.length).toBe(3)
    expect(p1.grammar_tokens).not.toContain('ICE')
    expect(p1.grammar_tokens).toEqual(expect.arrayContaining(['WIND', 'FORCE', 'SUMMON', 'WAVE', 'T5_DOMAIN']))
    expect(p1.choreography.stages.map(s => s.kind)).toEqual(['AURA_SWIRL', 'CONSTRUCT_ARRAY', 'DIRECTIONAL_SWARM'])
    expect(p1.choreography.stages[0].particleShape).toBe('petal')
    expect(p1.choreography.stages[1].constructShape).toBe('blade')
    expect(p1.choreography.stages[2].direction).toBe('forward')
    expect(p1.choreography.stages[2].slicing).toBe(true)
    expect(p1.choreography.stages[2].shatterPrevious).toBe(true)
    expect(toNativeGrimoireSpell(p1).vfx_threejs.max_particles).toBeLessThanOrEqual(400)

    // B6 regression cases
    const beam = compileNaturalLanguagePower('Fire a giant laser beam forward')
    expect(beam.choreography.stages[0].kind).toBe('BEAM_CHANNEL')

    const wall = compileNaturalLanguagePower('Raise a stone wall in front of me')
    expect(wall.choreography.stages[0].kind).toBe('CONSTRUCT_ARRAY')
    expect(wall.choreography.stages[0].spatial).toBe('FORWARD_WALL')
    expect(wall.voxel_op.action).toBe('PLACE_BLOCK')

    const walk = compileNaturalLanguagePower('I want to walk forward')
    expect(walk.choreography.stages[0].kind).not.toBe('DIRECTIONAL_SWARM')
    expect(walk.choreography.stages[0].slicing).toBe(false)

    const flames = compileNaturalLanguagePower('Summon flames around me')
    const crystals = compileNaturalLanguagePower('Summon crystals around me')
    const rocks = compileNaturalLanguagePower('Hurl boulders and rocks')
    expect(flames.choreography.paletteName).toBe('inferno')
    expect(flames.composition.elements).toContain('FIRE')
    expect(crystals.choreography.paletteName).toBe('glacial')
    expect(crystals.composition.elements).toContain('ICE')
    expect(rocks.choreography.paletteName).toBe('tectonic')
    expect(rocks.composition.elements).toContain('EARTH')
    // N1: distinct prompts never collide on spell_id
    expect(flames.spell_id).not.toBe(crystals.spell_id)

    const plainThen = compileNaturalLanguagePower('Call down thunderbolts, then a black hole')
    expect(plainThen.choreography.stages.length).toBe(2)
  })

  it('enforces <= 400 and < 80 caps (B1), disposes InstancedMesh buffers (B2), renders beam/burst/ring (B3), and supports arbitrary stage order (B4, B5)', () => {
    const pSakura = compileNaturalLanguagePower(
      'I want a power that summons pedals around me and then becomes large standing Katana blades. that then turn into millions of cherry blossom petals that are razor sharp and slice everything to pieces and in the direct front of me.',
    )

    // B1 & B2: two overlapping casts stay <= 400 AND fire InstancedMesh dispose event
    const scene = new THREE.Scene()
    const choreo = new StageChoreographyRenderer(scene, { vramParticleCap: 400 })
    const inst1 = choreo.spawn(pSakura, new THREE.Vector3(0, 1, 0), new THREE.Vector3(0, 0, -1))
    let disposedCount = 0
    inst1.instancedParticles.addEventListener('dispose', () => {
      disposedCount += 1
    })
    choreo.spawn(pSakura, new THREE.Vector3(0, 1, 0), new THREE.Vector3(0, 0, -1))
    expect(choreo.activeInstanceCount).toBeLessThanOrEqual(400)
    expect(disposedCount).toBe(1) // first instance evicted & InstancedMesh.dispose() fired!

    // B1 low cap (< 80)
    const lowCap = new StageChoreographyRenderer(scene, { vramParticleCap: 40 })
    lowCap.spawn(pSakura, new THREE.Vector3(0, 1, 0), new THREE.Vector3(0, 0, -1))
    expect(lowCap.activeInstanceCount).toBeLessThanOrEqual(40)
    lowCap.dispose()

    // B3 & B5: BEAM_CHANNEL and RADIAL_BURST differ from AURA_SWIRL and never trigger slash weight
    const pAura = compileNaturalLanguagePower('Summon embers around me')
    const pBeam = compileNaturalLanguagePower('Unleash a plasma beam from my hands')
    const pBurst = compileNaturalLanguagePower('Detonate a massive shockwave nova')

    const cAura = new StageChoreographyRenderer(scene, { vramParticleCap: 120 })
    const cBeam = new StageChoreographyRenderer(scene, { vramParticleCap: 120 })
    const cBurst = new StageChoreographyRenderer(scene, { vramParticleCap: 120 })
    const aInst = cAura.spawn(pAura, new THREE.Vector3(0, 1, 0))
    const bInst = cBeam.spawn(pBeam, new THREE.Vector3(0, 1, 0))
    const rInst = cBurst.spawn(pBurst, new THREE.Vector3(0, 1, 0))
    cAura.seekNormalized(0.5)
    cBeam.seekNormalized(0.5)
    cBurst.seekNormalized(0.5)

    expect(bInst.beamRig?.group.visible).toBe(true)
    expect(rInst.burstRig?.group.visible).toBe(true)
    expect(cBeam.getStageWeights().slash).toBe(0)
    expect(cBeam.getStageWeights().beam).toBeGreaterThan(0.5)
    expect(Array.from(bInst.instancedParticles.instanceMatrix.array)).not.toEqual(
      Array.from(aInst.instancedParticles.instanceMatrix.array),
    )
    expect(Array.from(rInst.instancedParticles.instanceMatrix.array)).not.toEqual(
      Array.from(aInst.instancedParticles.instanceMatrix.array),
    )

    // R5-1: RADIAL_BURST shockwave ring expands equally along X and Z and never sinks below floor
    cBurst.seekNormalized(0.2)
    rInst.burstRig.ringMesh.updateMatrixWorld(true)
    const boxEarly = new THREE.Box3().setFromObject(rInst.burstRig.ringMesh)
    const sizeEarly = new THREE.Vector3()
    boxEarly.getSize(sizeEarly)

    cBurst.seekNormalized(0.75)
    rInst.burstRig.ringMesh.updateMatrixWorld(true)
    const boxLate = new THREE.Box3().setFromObject(rInst.burstRig.ringMesh)
    const sizeLate = new THREE.Vector3()
    boxLate.getSize(sizeLate)

    expect(Math.abs(sizeEarly.x - sizeEarly.z)).toBeLessThan(0.05)
    expect(Math.abs(sizeLate.x - sizeLate.z)).toBeLessThan(0.05)
    expect(sizeLate.x).toBeGreaterThan(sizeEarly.x + 2.0)
    expect(sizeLate.z).toBeGreaterThan(sizeEarly.z + 2.0)
    expect(boxLate.min.y).toBeGreaterThan(0)

    cAura.dispose()
    cBeam.dispose()
    cBurst.dispose()

    // B3 RING_AROUND_CASTER constructs placed in a 360-degree circle
    const pRing = compileNaturalLanguagePower('Summon a ring of standing swords around me')
    expect(pRing.choreography.stages[0].spatial).toBe('RING_AROUND_CASTER')
    const cRing = new StageChoreographyRenderer(scene, { vramParticleCap: 120 })
    const ringInst = cRing.spawn(pRing, new THREE.Vector3(0, 1, 0))
    const xs = ringInst.constructGroups[0].items.map(it => it.x)
    const zs = ringInst.constructGroups[0].items.map(it => it.z)
    expect(Math.max(...zs) - Math.min(...zs)).toBeGreaterThan(5.0)
    expect(Math.max(...xs) - Math.min(...xs)).toBeGreaterThan(5.0)
    cRing.dispose()

    // B4: Swarm-before-construct shows constructs in Stage 3 (never prematurely shattered!)
    const pSwarmThenSwords = compileNaturalLanguagePower(
      'Summon petals around me, then scatter razor petals forward, then raise standing katana blades',
    )
    const cOrder = new StageChoreographyRenderer(scene, { vramParticleCap: 120 })
    cOrder.spawn(pSwarmThenSwords, new THREE.Vector3(0, 1, 0))
    const stage3Info = cOrder.seekNormalized(0.82)
    expect(stage3Info.visibleConstructs).toBeGreaterThan(0)
    cOrder.dispose()

    // B4 & R5-2: Repeated constructs followed by a swarm retract first group before second rises (no overlap!)
    const pDoubleConstruct = compileNaturalLanguagePower(
      'Summon swords, turn into stone pillars, then shatter into millions of petals that slice forward',
    )
    const cDouble = new StageChoreographyRenderer(scene, { vramParticleCap: 120 })
    const dInst = cDouble.spawn(pDoubleConstruct, new THREE.Vector3(0, 1, 0))
    expect(dInst.constructGroups.length).toBe(2)
    cDouble.seekNormalized(0.55)
    const firstGroupVisible = dInst.constructGroups[0].items.filter(it => it.mesh.visible).length
    const secondGroupVisible = dInst.constructGroups[1].items.filter(it => it.mesh.visible).length
    expect(firstGroupVisible).toBe(0)
    expect(secondGroupVisible).toBeGreaterThan(0)
    cDouble.dispose()

    choreo.dispose()
    expect(choreo.activeCount).toBe(0)
  })
})

describe('Combinatorial Modular Spell Pressure Test (multi-round bounds & caps)', () => {
  it('sustains 3 rounds x 26 custom spells with strictly bounded HUD, manifest, LRU, and VRAM particle caps', async () => {
    const renderer = makeMockRenderer()
    const scene = new THREE.Scene()
    const rig = createDummyHeroRig()
    const bridge = new EffekseerBridge(renderer, scene, { vramParticleCap: 400 })
    await bridge.init()
    const shaders = new ShaderVFXRegistry(renderer, { fetchImpl: null })
    const motion = new MotionController(rig, { loader: {} })
    const sprites = new SpriteFXLayer(null, { fetchImpl: null })
    const governor = new EscalationGovernor({ throttleHoldMs: 120, windowSize: 6 })
    const voxelOps = []

    const manager = new AbilityManager({
      effekseerBridge: bridge,
      shaderRegistry: shaders,
      motionController: motion,
      spriteLayer: sprites,
      governor,
      maxDynamicAbilities: 16,
      onVoxelOp: op => voxelOps.push(op),
    })
    await manager.loadManifest(realManifest)

    const report = runSpellPressureTest({
      abilityManager: manager,
      rounds: 3,
      vramParticleCap: 400,
    })

    expect(report.status).toBe('PASS')
    expect(report.violations).toEqual([])
    expect(report.totalSpellsCompiled).toBe(PRESSURE_TEST_SPELLS.length * 3)
    expect(report.fizzlesVerified).toBe(1)
    expect(report.particleCapRespected).toBe(true)
    expect(report.maxActiveParticles).toBeLessThanOrEqual(400)
    expect(report.manifestCount).toBe(4)
    expect(report.hudCooldownEntries).toBe(4)
    expect(report.dynamicCacheSize).toBeLessThanOrEqual(16)
    expect(manager.cooldownCacheSize).toBeLessThanOrEqual(20)
    expect(motion.cachedClipCount).toBeLessThanOrEqual(22)
    expect(report.tiersExercised).toEqual([1, 2, 3, 4, 5])
    for (const compound of Object.values(NAMED_COMPOUNDS)) {
      expect(report.uniqueCompounds).toContain(compound.name)
    }
    expect(report.voxelOpsExercised).toEqual(
      expect.arrayContaining(['NONE', 'PLACE_BLOCK', 'CARVE_CYLINDER', 'CARVE_SPHERE', 'MELT', 'FREEZE']),
    )
    expect(voxelOps.length).toBe(PRESSURE_TEST_SPELLS.length * 3)
    expect(governor.level).not.toBe('NORMAL')
    expect(bridge.activeEmitterCount).toBeLessThanOrEqual(governor.maxConcurrentEmitters)
    expect(shaders.activeCount).toBeLessThanOrEqual(governor.maxConcurrentUltimates)
  })
})
