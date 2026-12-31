import * as THREE from 'three'
import { describe, it, expect, vi } from 'vitest'
import {
  CORE_VFX_PRIMITIVES,
  buildFirearmRig,
  buildFlameMesh,
  buildSpellPrimitiveGeometry,
  packStructMask,
} from '../src/abilities/StructuralProfile.js'
import {
  evaluateDampedRecoil,
  evaluateFlameFlicker,
  stepFirearmKinetics,
  stepFlameKinetics,
} from '../src/abilities/KineticPass.js'
import {
  PANTHEON_13_CARTRIDGES,
  STYLE_CARTRIDGES,
  STYLE_VFX_MATRIX,
  StyleVFXAdapter,
  computeSteppedTime,
  resolveStyleCartridge,
  resolveStyleConstraints,
} from '../src/abilities/StyleVFXAdapter.js'
import { compileSpell, compiledSpellToAbility } from '../src/magic/spell_compiler.js'
import { compileNaturalLanguagePower, toNativeGrimoireSpell } from '../src/magic/prompt_compiler.js'
import { StageChoreographyRenderer } from '../src/abilities/StageChoreographyRenderer.js'
import { EffekseerBridge } from '../src/abilities/EffekseerBridge.js'
import { AbilityManager } from '../src/abilities/AbilityManager.js'
import { MotionController, createDummyHeroRig } from '../src/abilities/MotionController.js'
import { ShaderVFXRegistry } from '../src/abilities/ShaderVFXRegistry.js'
import { SpriteFXLayer } from '../src/abilities/SpriteFXLayer.js'
import { EscalationGovernor } from '../src/perf/EscalationGovernor.js'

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

describe('13 Pantheon (+ Felt) Style Cartridges & 5-Primitive VFX Matrix', () => {
  it('reconciles all 13 Pantheon / Trollie Morph rooms + Felt + Standard and maps all 5 Spell IR primitives', () => {
    expect(PANTHEON_13_CARTRIDGES.length).toBe(13)
    const ids = PANTHEON_13_CARTRIDGES.map(c => c.id)
    expect(ids).toEqual([
      'magnetic_ferrofluid',
      'oscilloscope_mercury',
      'encrypted_ascii_swarm',
      'origami_folder',
      'low_poly_glitch_blob',
      'snapping_block_swarm',
      'stepped_clay',
      'chroma_key_gel',
      'cursor_wireframe',
      'bleeding_ink_wash',
      'graphite_dust',
      'living_paint_dab',
      'braided_cord',
    ])

    // Explicit Felt cartridge + aliases resolve cleanly
    expect(resolveStyleCartridge('felt').id).toBe('felt')
    expect(resolveStyleCartridge('knit').id).toBe('braided_cord')
    expect(resolveStyleCartridge('wire').id).toBe('cursor_wireframe')
    expect(resolveStyleCartridge('lego').id).toBe('snapping_block_swarm')
    expect(resolveStyleCartridge('ps1').id).toBe('low_poly_glitch_blob')
    expect(resolveStyleCartridge('ascii').id).toBe('encrypted_ascii_swarm')
    expect(resolveStyleCartridge('origami').id).toBe('origami_folder')
    expect(resolveStyleCartridge('clay').id).toBe('stepped_clay')
    expect(resolveStyleCartridge('ferrofluid').id).toBe('magnetic_ferrofluid')
    expect(resolveStyleCartridge('mercury').id).toBe('oscilloscope_mercury')
    expect(resolveStyleCartridge('gel').id).toBe('chroma_key_gel')
    expect(resolveStyleCartridge('ink').id).toBe('bleeding_ink_wash')
    expect(resolveStyleCartridge('graphite').id).toBe('graphite_dust')
    expect(resolveStyleCartridge('paint').id).toBe('living_paint_dab')

    // Every cartridge defines all 5 core Spell IR primitives
    for (const cartridge of STYLE_CARTRIDGES) {
      expect(STYLE_VFX_MATRIX[cartridge.id]).toBe(cartridge)
      for (const prim of CORE_VFX_PRIMITIVES) {
        expect(typeof cartridge.primitives[prim]).toBe('string')
        expect(cartridge.primitives[prim].length).toBeGreaterThan(10)
      }
    }
  })

  it('enforces the shared 5-uniform contract and swaps all 14 styles live without recompiling spell logic', () => {
    const adapter = new StyleVFXAdapter({ initialStyle: 'braided_cord' })
    const mat = adapter.createMaterial({
      primitiveType: 'block',
      structuralProfile: { silhouetteLock: 0.2, seamHardness: 0.1, allowStyleSteppedFPS: true },
      primaryColor: '#FF5500',
      secondaryColor: '#FFD166',
    })

    // All 5 canonical Spell IR uniforms exist
    expect(mat.uniforms.uElementColor.value).toBeInstanceOf(THREE.Color)
    expect(mat.uniforms.uIntensity.value).toBe(1.0)
    expect(mat.uniforms.uLifecyclePhase.value).toBe(0.0)
    expect(mat.uniforms.uSteppedTime.value).toBe(0.0)
    expect(mat.uniforms.uImpactPoint.value).toBeInstanceOf(THREE.Vector3)

    // Live style swap updates uStyleId without rebuilding material
    for (const c of STYLE_CARTRIDGES) {
      adapter.setStyle(c.id)
      expect(mat.uniforms.uStyleId.value).toBe(c.shaderCode)
    }

    // Impact recording propagates to uImpactPoint + uImpactStrength
    adapter.recordImpact(new THREE.Vector3(1.5, 2.0, -3.5), 0.9)
    expect(mat.uniforms.uImpactPoint.value.toArray()).toEqual([1.5, 2.0, -3.5])
    expect(mat.uniforms.uImpactStrength.value).toBeCloseTo(0.9, 5)

    // Clay steps uSteppedTime at 12 FPS when allowStyleSteppedFPS is true
    adapter.setStyle('stepped_clay')
    adapter.update(0.05) // 0.05s -> floor(0.05 * 12) / 12 = 0
    expect(mat.uniforms.uSteppedTime.value).toBeCloseTo(0, 5)
    adapter.update(0.05) // 0.10s -> floor(0.10 * 12) / 12 = 1/12
    expect(mat.uniforms.uSteppedTime.value).toBeCloseTo(1 / 12, 5)

    // Dispose removes tracked material cleanly
    mat.dispose()
    expect(adapter.trackedMaterialCount).toBe(0)
  })
})

describe('Case Study A — Elemental Flicker (Knitted Fire)', () => {
  it('computes non-periodic incommensurate flicker curve, packs vHeat in aStructMask.a, and displaces upper 60% via Stage 2 advection', () => {
    const samples = [0.0, 0.07, 0.19, 0.41, 0.73, 1.15].map(t => evaluateFlameFlicker(t))
    expect(new Set(samples.map(v => v.toFixed(4))).size).toBe(samples.length)
    expect(Math.min(...samples)).toBeGreaterThan(0.15)
    expect(Math.max(...samples)).toBeGreaterThan(1.05)

    const { mesh, geometry } = buildFlameMesh({ height: 2.4, radius: 0.45, silhouetteLock: 0.15 })
    const mask = geometry.attributes.aStructMask
    expect(mask).toBeDefined()
    expect(mask.itemSize).toBe(4)

    // Verify vHeat gradient (A channel: ~1.0 at base y=0, ~0.0 at tip y=height)
    const pos = geometry.attributes.position
    let baseHeatMax = 0
    let tipHeatMin = 1
    for (let i = 0; i < pos.count; i += 1) {
      const y = pos.getY(i)
      const heat = mask.getW(i)
      if (y < 0.1) baseHeatMax = Math.max(baseHeatMax, heat)
      if (y > 2.3) tipHeatMin = Math.min(tipHeatMin, heat)
    }
    expect(baseHeatMax).toBeGreaterThan(0.95)
    expect(tipHeatMin).toBeLessThan(0.05)

    // Step Stage 2 flame kinetics: upper vertices advect & displace cleanly
    const res = stepFlameKinetics(mesh, 0.42, { advectionSpeed: 3.8, curlNoiseFrequency: 2.4, flickerFrequencies: [11.0, 17.3], tipPinchOff: true }, 1.0)
    expect(res.peakDisplacement).toBeGreaterThan(0.05)
    expect(res.advectionOffset).toBeGreaterThan(1.0)
    expect(res.flickerIntensity).toBeGreaterThan(0.2)
  })
})

describe('Case Study B — Rugged Manufactured Form (Conjured Guns)', () => {
  it('builds the sub-rigged firearm hierarchy with creaseLock masks, snappy recoil (zero squishy overshoot), and clamps Clay/Knit constraints', () => {
    const rifle = buildFirearmRig({ variant: 'rifle', silhouetteLock: 0.92, seamHardness: 0.95 })
    expect(rifle.bones.root_receiver).toBeDefined()
    expect(rifle.bones.bone_slide).toBeDefined()
    expect(rifle.bones.bone_trigger).toBeDefined()
    expect(rifle.bones.bone_barrel_tip).toBeDefined()
    expect(rifle.bones.socket_eject).toBeDefined()

    // Every firearm mesh carries aStructMask with high silhouetteLock (>= 0.85)
    for (const m of rifle.meshes) {
      const mask = m.geometry.attributes.aStructMask
      expect(mask).toBeDefined()
      expect(mask.getX(0)).toBeGreaterThanOrEqual(0.85)
    }

    // Damped recoil peaks within 2 frames (~32ms) and returns monotonically without negative bounce
    const peak = evaluateDampedRecoil(0.031)
    const midReturn = evaluateDampedRecoil(0.07)
    const lateReturn = evaluateDampedRecoil(0.13)
    const settled = evaluateDampedRecoil(0.2)
    expect(peak).toBeGreaterThan(0.95)
    expect(midReturn).toBeLessThan(peak)
    expect(midReturn).toBeGreaterThan(lateReturn)
    expect(lateReturn).toBeGreaterThan(0)
    expect(settled).toBe(0)

    // Stage 2 firearm kinetics drive slide blowback & trigger pull
    const kState = { lastShotIndex: -1 }
    const kick = stepFirearmKinetics(rifle, 0.03, 0.016, { fire: { slideBlowbackDist: 0.08, fireRateHz: 4.0, ejectCasings: true } }, kState)
    expect(kick.recoil).toBeGreaterThan(0.9)
    expect(kick.slideOffset).toBeGreaterThan(0.07)
    expect(kick.ejectShell).toBe(true)
    expect(rifle.bones.bone_slide.position.z).toBeGreaterThan(rifle.restSlideZ)

    // Style overrides clamp Clay wobble tightly & tighten Knit gauge to 2.5x while disabling 12 FPS stepping
    const clay = resolveStyleCartridge('stepped_clay')
    const knit = resolveStyleCartridge('braided_cord')
    const profile = { rigTemplate: 'firearm_rifle_v1', silhouetteLock: 0.92, seamHardness: 0.95, allowStyleSteppedFPS: false }
    const overrides = { stepped_clay: { maxWobbleDisplacement: 0.002 }, braided_cord: { stitchGaugeMultiplier: 2.5 } }

    const clayC = resolveStyleConstraints(clay, profile, overrides)
    expect(clayC.allowStyleSteppedFPS).toBe(false)
    expect(clayC.deformationBudget).toBeLessThanOrEqual(0.02)
    expect(computeSteppedTime(0.05, clayC.fpsCap, clayC.allowStyleSteppedFPS)).toBeCloseTo(0.05, 5)

    const knitC = resolveStyleConstraints(knit, profile, overrides)
    expect(knitC.stitchGauge).toBe(2.5)
  })
})

describe('Composite Text-to-Ability Generation & 3-Layer Runtime Integration', () => {
  it('compiles "Conjure a heavy rotary minigun that shoots blue fire" into dual structural classes with attached blue flame emitter', () => {
    const compiled = compileNaturalLanguagePower('Conjure a heavy rotary minigun that shoots blue fire', { vramParticleCap: 400 })

    // Primary object: manufactured_rigid rotary minigun
    expect(compiled.structuralClass).toBe('manufactured_rigid')
    expect(compiled.structuralProfile.rigTemplate).toBe('firearm_rotary_v1')
    expect(compiled.structuralProfile.silhouetteLock).toBe(0.95)
    expect(compiled.structuralProfile.seamHardness).toBe(0.95)
    expect(compiled.structuralProfile.allowStyleSteppedFPS).toBe(false)
    expect(compiled.kineticProfile.fire.rotaryRpm).toBeGreaterThan(1000)

    // Secondary emitter: blue elemental_fluid flame attached to bone_barrel_tip
    expect(compiled.compositeParts.length).toBe(1)
    const sec = compiled.compositeParts[0]
    expect(sec.attachSocket).toBe('bone_barrel_tip')
    expect(sec.structuralClass).toBe('elemental_fluid')
    expect(sec.structuralProfile.silhouetteLock).toBe(0.1)
    expect(sec.structuralProfile.allowStyleSteppedFPS).toBe(true)
    expect(sec.primaryColor).toBe('#38BDF8')

    // Native grimoire export preserves schema-compliant snake_case extensions
    const native = toNativeGrimoireSpell(compiled)
    expect(native.structural_class).toBe('manufactured_rigid')
    expect(native.structural_profile.rig_template).toBe('firearm_rotary_v1')
    expect(native.composite_parts[0].attach_socket).toBe('bone_barrel_tip')
    expect(native.vfx_threejs.max_particles).toBeLessThanOrEqual(400)

    // Render live through StageChoreographyRenderer + StyleVFXAdapter across Clay, Knit, and Wireframe
    const scene = new THREE.Scene()
    const adapter = new StyleVFXAdapter({ initialStyle: 'stepped_clay' })
    const renderer = new StageChoreographyRenderer(scene, { vramParticleCap: 400, styleAdapter: adapter })
    const inst = renderer.spawn(compiled, new THREE.Vector3(0, 0, 0), new THREE.Vector3(0, 0, -1))
    expect(inst.conjuredRig).toBeTruthy()
    expect(inst.conjuredRig.rig.bones.bone_barrel_cluster).toBeTruthy()
    expect(inst.flamePlume).toBeTruthy()
    expect(inst.flamePlume.attachedToRig).toBe(true)

    // Verify independent stepped-FPS policy: minigun rigid parts stay smooth (0.0), blue flame steps (1.0)
    const rigidMat = inst.conjuredRig.rig.meshes[0].material
    const flameMat = inst.flamePlume.material
    expect(rigidMat.uniforms.uAllowSteppedFPS.value).toBe(0.0)
    expect(flameMat.uniforms.uAllowSteppedFPS.value).toBe(1.0)

    renderer.update(0.032)
    adapter.update(0.032)
    const info = renderer.getActiveStageInfo()
    expect(info.hasConjuredRig).toBe(true)
    expect(info.hasFlamePlume).toBe(true)
    expect(info.firearmState.barrelAngle).toBeGreaterThan(0)
    expect(info.flameState.peakDisplacement).toBeGreaterThan(0)

    // Swap live to Knit and Wireframe with zero recompilation
    adapter.setStyle('knit')
    expect(rigidMat.uniforms.uStyleId.value).toBe(13)
    expect(flameMat.uniforms.uStyleId.value).toBe(13)
    expect(rigidMat.uniforms.uStitchGauge.value).toBe(2.5)

    adapter.setStyle('wire')
    expect(rigidMat.uniforms.uStyleId.value).toBe(9)

    renderer.dispose()
    expect(adapter.trackedMaterialCount).toBe(0)
  })

  it('routes all 5 core Spell IR primitives through EffekseerBridge + StyleVFXAdapter with aStructMask packed', async () => {
    const mockRenderer = makeMockRenderer()
    const scene = new THREE.Scene()
    const adapter = new StyleVFXAdapter({ initialStyle: 'magnetic_ferrofluid' })
    const bridge = new EffekseerBridge(mockRenderer, scene, { styleAdapter: adapter })
    await bridge.init()

    const manager = new AbilityManager({
      effekseerBridge: bridge,
      shaderRegistry: new ShaderVFXRegistry(mockRenderer, { fetchImpl: null }),
      motionController: new MotionController(createDummyHeroRig(), { loader: {} }),
      spriteLayer: new SpriteFXLayer(null, { fetchImpl: null }),
      styleAdapter: adapter,
      governor: new EscalationGovernor(),
    })

    const primitiveTokens = [
      ['FIRE', 'SPHERE', 'T2_PIERCE'],
      ['LIGHTNING', 'BOLT', 'T1_SNAP'],
      ['FIRE', 'BEAM', 'T5_DOMAIN'],
      ['EARTH', 'BLOCK', 'PROTECT_WALL', 'T3_CHAIN'],
      ['WIND', 'ZONE', 'T4_BURST'],
    ]
    const seenPrimitives = new Set()
    for (const tokens of primitiveTokens) {
      const spell = compileSpell(tokens)
      seenPrimitives.add(spell.vfxPrimitive)
      const res = manager.triggerCompiledSpell(spell, { bypassCooldown: true })
      expect(res.ok).toBe(true)
      expect(adapter.trackedMaterialCount).toBeGreaterThanOrEqual(1)
      expect(bridge.activeParticleCount).toBeLessThanOrEqual(400)
    }
    expect(Array.from(seenPrimitives).sort()).toEqual(['beam', 'block', 'bolt', 'impact', 'sphere'])
    // Eviction under 400-particle cap cleanly disposes old StyleVFXAdapter materials (zero leak)
    expect(adapter.trackedMaterialCount).toBeLessThanOrEqual(bridge.activeEmitterCount)

    // Verify all 5 primitive geometries carry aStructMask
    for (const prim of CORE_VFX_PRIMITIVES) {
      const g = buildSpellPrimitiveGeometry(prim)
      expect(g.attributes.aStructMask).toBeDefined()
      expect(g.attributes.aStructMask.itemSize).toBe(4)
      g.dispose()
    }

    // Verify packStructMask clamps out-of-range inputs safely
    const box = packStructMask(new THREE.BoxGeometry(1, 1, 1), { silhouetteLock: 2.0, kineticEnergy: -1.0, seamHardness: 0.5, elementalPhase: 0.8 })
    expect(box.attributes.aStructMask.getX(0)).toBe(1.0)
    expect(box.attributes.aStructMask.getY(0)).toBe(0.0)
    box.dispose()

    manager.update(0.05)
    bridge.dispose()
    expect(adapter.trackedMaterialCount).toBe(0)
  })
})
