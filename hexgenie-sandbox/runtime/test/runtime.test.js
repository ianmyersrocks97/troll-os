import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import * as THREE from 'three'
import { describe, it, expect, vi } from 'vitest'
import { EscalationGovernor } from '../src/perf/EscalationGovernor.js'
import { GestureRouter } from '../src/input/GestureRouter.js'
import { EffekseerBridge } from '../src/abilities/EffekseerBridge.js'
import { ShaderVFXRegistry } from '../src/abilities/ShaderVFXRegistry.js'
import { MotionController, createDummyHeroRig, RIG_BONES } from '../src/abilities/MotionController.js'
import { SpriteFXLayer } from '../src/abilities/SpriteFXLayer.js'
import { AbilityManager, validateManifest } from '../src/abilities/AbilityManager.js'
import { compileSpell, compiledSpellToAbility } from '../src/magic/spell_compiler.js'
import { safeResolveAsset } from '../vite.config.js'

const sandboxRoot = resolve(import.meta.dirname, '..', '..')
const realManifest = JSON.parse(readFileSync(resolve(sandboxRoot, 'assets/manifests/abilities.json'), 'utf8'))

function makeMockRenderer() {
  const calls = []
  const clearColor = new THREE.Color(0x112233)
  let clearAlpha = 1.0
  return {
    calls,
    autoClear: true,
    _target: null,
    resetState: vi.fn(() => calls.push('resetState')),
    getContext: vi.fn(() => null),
    getRenderTarget: vi.fn(function () {
      return this._target
    }),
    setRenderTarget: vi.fn(function (rt) {
      this._target = rt
      calls.push(`setRenderTarget:${rt ? `${rt.width}x${rt.height}` : 'screen'}`)
    }),
    getClearColor: vi.fn(target => target.copy(clearColor)),
    getClearAlpha: vi.fn(() => clearAlpha),
    setClearColor: vi.fn((c, a) => {
      clearColor.set(c)
      if (a !== undefined) clearAlpha = a
      calls.push(`setClearColor:${clearColor.getHexString()}:${clearAlpha}`)
    }),
    clear: vi.fn(() => calls.push('clear')),
    render: vi.fn(() => calls.push('render')),
  }
}

describe('AbilityManifest validation & Vite asset resolver', () => {
  it('accepts the real 4-tier starter abilities.json', () => {
    const res = validateManifest(realManifest)
    expect(res.valid).toBe(true)
    expect(res.errors).toEqual([])
    expect(realManifest.abilities.map(a => a.tier)).toEqual([1, 2, 3, 4])
  })

  it('rejects path traversal, duplicate IDs, and out-of-range tiers', () => {
    const bad = {
      version: '',
      abilities: [
        {
          id: 'street_shockwave_slam',
          tier: 9,
          cooldownMs: 100,
          animation: { clip: '/assets/../secret.glb' },
        },
        {
          id: 'street_shockwave_slam',
          tier: 1,
          cooldownMs: 1000,
          vfx: { path: 'C:\\evil.efkefc' },
        },
      ],
    }
    const res = validateManifest(bad)
    expect(res.valid).toBe(false)
    expect(res.errors.length).toBeGreaterThanOrEqual(5)
  })

  it('safeResolveAsset serves regular files under assets/ and rejects directories & traversal', () => {
    const assetsDir = resolve(sandboxRoot, 'assets')
    expect(safeResolveAsset('/assets/manifests/abilities.json', assetsDir)).toBeTruthy()
    expect(safeResolveAsset('/assets/manifests', assetsDir)).toBeNull()
    expect(safeResolveAsset('/assets/../README.md', assetsDir)).toBeNull()
    expect(safeResolveAsset('/assets/does_not_exist.glb', assetsDir)).toBeNull()
  })
})

describe('EscalationGovernor', () => {
  it('throttles shader scale and emitter caps below 55 FPS and recovers above 58 FPS', () => {
    const gov = new EscalationGovernor({ throttleHoldMs: 200, recoverHoldMs: 300, windowSize: 6 })
    expect(gov.level).toBe('NORMAL')
    expect(gov.shaderResolutionScale).toBe(1.0)

    for (let i = 0; i < 12; i += 1) gov.recordFrame(30)
    expect(gov.level).toBe('THROTTLED')
    expect(gov.forceHalfResShaders).toBe(true)
    expect(gov.shaderResolutionScale).toBeLessThan(1.0)
    expect(gov.maxConcurrentEmitters).toBeLessThan(8)
    expect(gov.maxConcurrentUltimates).toBe(1)

    for (let i = 0; i < 12; i += 1) gov.recordFrame(40)
    expect(gov.level).toBe('CRITICAL')
    expect(gov.shaderResolutionScale).toBe(0.5)

    for (let i = 0; i < 50; i += 1) gov.recordFrame(16)
    expect(gov.level).toBe('NORMAL')
    expect(gov.forceHalfResShaders).toBe(false)
    expect(gov.shaderResolutionScale).toBe(1.0)
  })
})

describe('GestureRouter', () => {
  it('maps manifest gestures, MediaPipe aliases, and hotkeys 1-4', () => {
    const events = []
    const router = new GestureRouter({ onTrigger: e => events.push(e) })
    const counts = router.loadManifest(realManifest)
    expect(counts).toEqual({ gestures: 4, hotkeys: 4 })

    expect(router.dispatchHotkey('1').abilityId).toBe('street_shockwave_slam')
    expect(router.dispatchGesture('OPEN_PALM_PUSH').abilityId).toBe('elemental_fireball')
    expect(router.dispatchGesture('PALM').abilityId).toBe('elemental_fireball')
    expect(router.ingestMediaPipeFrame({ upwardSwipe: true }).abilityId).toBe('cosmic_flight_dash')
    expect(router.ingestMediaPipeFrame({ twoHandHold: true }).abilityId).toBe('kaiju_atomic_beam')
    expect(router.dispatchGesture('UNKNOWN_MOVE').matched).toBe(false)
    expect(events.length).toBe(5)
  })
})

describe('EffekseerBridge WebGL state isolation, WASM eviction & path-keyed reuse', () => {
  it('calls renderer.resetState() after draw() even on throw, loads at 1.0 scale, reuses by path for compiled spells, and evicts WASM handles', async () => {
    const renderer = makeMockRenderer()
    const scene = new THREE.Scene()
    const callOrder = []
    const handles = []

    const mockContext = {
      init: vi.fn(),
      loadEffect: vi.fn((path, scale, onLoad) => {
        const eff = { path, scale }
        onLoad()
        return eff
      }),
      play: vi.fn(() => {
        const h = { exists: true, stopped: false, setScale: vi.fn(), stop: vi.fn(() => { h.exists = false; h.stopped = true }) }
        handles.push(h)
        return h
      }),
      setProjectionMatrix: vi.fn(),
      setCameraMatrix: vi.fn(),
      update: vi.fn(),
      draw: vi.fn(() => callOrder.push('effekseer.draw')),
      stopAll: vi.fn(),
    }
    renderer.resetState.mockImplementation(() => callOrder.push('renderer.resetState'))

    const mockGlobal = {
      initRuntime: vi.fn((_url, ok) => ok()),
      createContext: vi.fn(() => mockContext),
    }
    renderer.getContext.mockReturnValue({ mockGl: true })

    const bridge = new EffekseerBridge(renderer, scene, { effekseerGlobal: mockGlobal, vramParticleCap: 2000 })
    const initRes = await bridge.init()
    expect(initRes.mode).toBe('wasm')

    await bridge.preloadEffect('kaiju_atomic_beam', realManifest.abilities[3].vfx)
    // Scale must be 1.0 on loadEffect so play() applies scale once!
    expect(mockContext.loadEffect).toHaveBeenCalledWith(realManifest.abilities[3].vfx.path, 1.0, expect.any(Function), expect.any(Function))

    // Compiled Tier 5 spell reuses the same preloaded .efkefc path in WASM mode
    const compiled = compileSpell(['FIRE', 'BEAM', 'T5_DOMAIN'])
    const adapted = compiledSpellToAbility(compiled)
    const spawnedCompiled = bridge.spawn(adapted, new THREE.Vector3(0, 1, 0), new THREE.Vector3(0, 0, -1), { maxEmitters: 8 })
    expect(spawnedCompiled.kind).toBe('wasm')
    expect(handles[0].setScale).toHaveBeenCalledTimes(1)

    // Spawn 10 handles with cap=8, then enforce cap down to 2 (8 -> 2 trim!)
    for (let i = 0; i < 10; i += 1) {
      bridge.spawn(realManifest.abilities[3], new THREE.Vector3(0, 1, 0), new THREE.Vector3(0, 0, -1), { maxEmitters: 8 })
    }
    expect(bridge.activeEmitterCount).toBe(8)
    bridge.enforceCap(2)
    expect(bridge.activeEmitterCount).toBe(2)
    expect(handles.filter(h => h.stopped).length).toBe(handles.length - 2)

    const camera = new THREE.PerspectiveCamera()
    bridge.update(0.016, camera)
    bridge.draw(camera)
    expect(callOrder).toEqual(['effekseer.draw', 'renderer.resetState'])

    // Fault injection: throw inside context.draw -> resetState STILL runs
    mockContext.draw.mockImplementationOnce(() => {
      callOrder.push('effekseer.draw.throw')
      throw new Error('simulated wasm draw error')
    })
    expect(() => bridge.draw(camera)).toThrow('simulated wasm draw error')
    expect(callOrder.slice(-2)).toEqual(['effekseer.draw.throw', 'renderer.resetState'])
  })

  it('trims fallback emitters 8 -> 2 when governor steps down', async () => {
    const renderer = makeMockRenderer()
    const scene = new THREE.Scene()
    const bridge = new EffekseerBridge(renderer, scene, { vramParticleCap: 2000 })
    await bridge.init()

    for (let i = 0; i < 8; i += 1) {
      bridge.spawn(realManifest.abilities[i % 4], new THREE.Vector3(0, 1, 0), new THREE.Vector3(0, 0, -1), { maxEmitters: 8 })
    }
    expect(bridge.activeEmitterCount).toBe(8)
    bridge.enforceCap(2)
    expect(bridge.activeEmitterCount).toBe(2)
    bridge.dispose()
  })
})

describe('ShaderVFXRegistry: RT caching, clear color hygiene, & cap trim 2 -> 1', () => {
  it('reuses cached render targets across mixed scales (zero thrashing) and trims 2 -> 1', async () => {
    const renderer = makeMockRenderer()
    const registry = new ShaderVFXRegistry(renderer, {
      fetchImpl: async url => {
        const rel = url.replace(/^\//, '')
        const text = readFileSync(resolve(sandboxRoot, rel), 'utf8')
        return { ok: true, text: async () => text }
      },
    })

    for (const ab of realManifest.abilities) {
      await registry.preloadShader(ab.ultimateShader.shaderId, ab.ultimateShader.shaderPath)
    }

    const gov = new EscalationGovernor()
    const p1 = registry.trigger(realManifest.abilities[2], { governor: gov })
    const p2 = registry.trigger(realManifest.abilities[3], { governor: gov })
    p1.halfRes = true
    p1.scale = 0.75
    p2.halfRes = true
    p2.scale = 0.5
    expect(registry.activeCount).toBe(2)

    for (let frame = 0; frame < 10; frame += 1) {
      registry.render(1280, 720)
    }
    // Cached per resolution: exactly 2 allocations total over 10 frames (not 20!)
    expect(registry.targetAllocationCount).toBe(2)
    // Clear color restored after half-res (0,0,0,0) clear
    expect(renderer.calls).toContain('setClearColor:000000:0')
    expect(renderer.calls.at(-1)).toBe('setClearColor:112233:1')

    // Step governor down -> 2 -> 1 trim!
    gov.maxConcurrentUltimates = 1
    registry.update(0.016, gov)
    expect(registry.activeCount).toBe(1)
    registry.dispose()
  })
})

describe('MotionController: finishing older clip never cancels newer ability', () => {
  it('stays on newly triggered ability when previous faded action emits finished', () => {
    const rig = createDummyHeroRig()
    for (const boneName of RIG_BONES) expect(rig.bones[boneName]).toBeDefined()
    const motion = new MotionController(rig, { loader: {} })

    motion.play('street_shockwave_slam', { blendInMs: 100 })
    const oldAction = motion._activeAction
    motion.play('kaiju_atomic_beam', { blendInMs: 150 })
    const newAction = motion._activeAction
    expect(newAction).not.toBe(oldAction)

    // Simulate old slam finishing right after beam started
    motion.mixer.dispatchEvent({ type: 'finished', action: oldAction })
    expect(motion._activeId).toBe('kaiju_atomic_beam')
    expect(motion._activeAction).toBe(newAction)

    // Only when the active beam itself finishes does rig return to idle
    motion.mixer.dispatchEvent({ type: 'finished', action: newAction })
    expect(motion._activeId).toBe('idle')
    motion.dispose()
  })
})

describe('AbilityManager integration', () => {
  it('orchestrates all 4 tiers with cooldowns, hitbox ticks, and bounded manifest HUD', async () => {
    const renderer = makeMockRenderer()
    const scene = new THREE.Scene()
    const rig = createDummyHeroRig()
    const hits = []
    const bridge = new EffekseerBridge(renderer, scene)
    await bridge.init()
    const shaders = new ShaderVFXRegistry(renderer, { fetchImpl: null })
    const motion = new MotionController(rig, { loader: {} })
    const sprites = new SpriteFXLayer(null, { fetchImpl: null })
    const governor = new EscalationGovernor()

    const manager = new AbilityManager({
      effekseerBridge: bridge,
      shaderRegistry: shaders,
      motionController: motion,
      spriteLayer: sprites,
      governor,
      onHitTick: h => hits.push(h),
    })

    await manager.loadManifest(realManifest)
    expect(manager.listAbilities().length).toBe(4)

    for (const ab of manager.listAbilities()) {
      const res = manager.trigger(ab.id)
      expect(res.ok).toBe(true)
      const dup = manager.trigger(ab.id)
      expect(dup.ok).toBe(false)
      expect(dup.reason).toBe('on_cooldown')
    }

    manager.update(0.25)
    expect(hits.length).toBeGreaterThanOrEqual(4)
    expect(sprites.activeSparkCount).toBe(4)
    expect(sprites.cooldownEntryCount).toBe(4)
  })
})
