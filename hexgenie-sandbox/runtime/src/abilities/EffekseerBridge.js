import * as THREE from 'three'
import { buildSpellPrimitiveGeometry, packStructMask } from './StructuralProfile.js'

/**
 * EffekseerBridge: mounts EffekseerForWebGL (1.80.8 WASM) onto the active
 * THREE.WebGLRenderer WebGL2 context when a pinned local WASM runtime is
 * available, and provides a WebGL2-safe procedural Three.js particle/beam
 * fallback otherwise.
 *
 * CRITICAL GUARD: `renderer.resetState()` is ALWAYS invoked immediately after
 * `effekseerContext.draw()` inside a `finally` block so Effekseer's raw WebGL2
 * state mutations never corrupt Three.js materials, lighting, or glyph passes.
 */
export class EffekseerBridge {
  constructor(renderer, scene, { effekseerGlobal = null, wasmUrl = null, vramParticleCap = 400, styleAdapter = null } = {}) {
    if (!renderer || typeof renderer.resetState !== 'function') {
      throw new Error('EffekseerBridge requires a THREE.WebGLRenderer with resetState()')
    }
    this.renderer = renderer
    this.scene = scene
    this.styleAdapter = styleAdapter
    this._effekseerGlobal = effekseerGlobal || globalThis.effekseer || null
    this._wasmUrl = wasmUrl
    this.vramParticleCap = Math.max(20, Number(vramParticleCap) || 400)
    this.context = null
    this.mode = 'fallback' // 'wasm' | 'fallback'
    this.ready = false
    this.resetStateCount = 0
    this.drawCount = 0

    // Keyed by canonical asset path so compiled spells reuse loaded .efkefc assets
    this._loadedEffectsByPath = new Map()
    this._activeFallbackEmitters = []
    this._activeWasmHandles = [] // FIFO: { handle, particleBudget }
    this._fallbackGroup = new THREE.Group()
    this._fallbackGroup.name = 'EffekseerFallbackLayer'
    if (this.scene) {
      this.scene.add(this._fallbackGroup)
    }
  }

  async init() {
    const gl = typeof this.renderer.getContext === 'function' ? this.renderer.getContext() : null
    if (this._effekseerGlobal && typeof this._effekseerGlobal.initRuntime === 'function' && gl) {
      try {
        await new Promise((resolve, reject) => {
          this._effekseerGlobal.initRuntime(
            this._wasmUrl || '/assets/vfx/effekseer.wasm',
            () => resolve(),
            err => reject(err instanceof Error ? err : new Error(String(err || 'Effekseer WASM init failed'))),
          )
        })
        const ctx = this._effekseerGlobal.createContext()
        ctx.init(gl, { instanceMaxCount: 2000, squareMaxCount: 10000 })
        this.context = ctx
        this.mode = 'wasm'
        this.ready = true
        return { mode: this.mode, ready: true }
      } catch {
        this.context = null
        this.mode = 'fallback'
      }
    }

    this.mode = 'fallback'
    this.ready = true
    return { mode: this.mode, ready: true }
  }

  static _canonicalPath(vfxConfig) {
    const raw = String(vfxConfig?.canonicalPath || vfxConfig?.path || '').trim()
    if (!raw) return ''
    try {
      if (/^https?:\/\//i.test(raw)) {
        return new URL(raw).pathname
      }
    } catch {
      // keep raw
    }
    return raw
  }

  async preloadEffect(id, vfxConfig) {
    if (!vfxConfig) return null
    const pathKey = EffekseerBridge._canonicalPath(vfxConfig) || String(id || '')
    if (!pathKey) return null
    if (this._loadedEffectsByPath.has(pathKey)) {
      return this._loadedEffectsByPath.get(pathKey)
    }

    if (this.mode === 'wasm' && this.context && vfxConfig.path) {
      try {
        // Load at unit scale (1.0) so per-ability scale is applied exactly once on play().
        // Resolve on microtask so synchronous onLoad callbacks still see the returned handle.
        const effect = await new Promise((resolve, reject) => {
          let handle = null
          handle = this.context.loadEffect(
            vfxConfig.path,
            1.0,
            () => Promise.resolve().then(() => resolve(handle)),
            (msg, url) => reject(new Error(`Effekseer loadEffect failed: ${msg} (${url})`)),
          )
        })
        const entry = { key: pathKey, kind: 'wasm', effect, config: vfxConfig }
        this._loadedEffectsByPath.set(pathKey, entry)
        return entry
      } catch {
        // Fall through cleanly to procedural fallback if compiled .efkefc is absent
      }
    }

    const entry = { key: pathKey, kind: 'fallback', effect: null, config: vfxConfig }
    this._loadedEffectsByPath.set(pathKey, entry)
    return entry
  }

  _pruneFinishedWasmHandles() {
    for (let i = this._activeWasmHandles.length - 1; i >= 0; i -= 1) {
      const h = this._activeWasmHandles[i].handle
      if (!h || (typeof h.exists === 'boolean' && !h.exists)) {
        this._activeWasmHandles.splice(i, 1)
      }
    }
  }

  get activeEmitterCount() {
    this._pruneFinishedWasmHandles()
    return this._activeWasmHandles.length + this._activeFallbackEmitters.length
  }

  get activeParticleCount() {
    this._pruneFinishedWasmHandles()
    let total = 0
    for (const item of this._activeWasmHandles) total += item.particleBudget
    for (const item of this._activeFallbackEmitters) total += item.particleBudget
    return total
  }

  _evictOldestEmitter() {
    if (this._activeWasmHandles.length > 0) {
      const oldest = this._activeWasmHandles.shift()
      try {
        oldest.handle?.stop?.()
      } catch {
        // ignore stop errors on expired handles
      }
      return true
    }
    const oldestFallback = this._activeFallbackEmitters.shift()
    if (oldestFallback) {
      this._disposeFallback(oldestFallback)
      return true
    }
    return false
  }

  /**
   * Trims active emitters (both WASM handles and procedural fallbacks) down to
   * `maxEmitters` and enforces `vramParticleCap`.
   */
  enforceCap(maxEmitters, maxParticles = this.vramParticleCap) {
    const cap = Math.max(0, Number(maxEmitters) || 0)
    const particleLimit = Math.max(20, Number(maxParticles) || this.vramParticleCap)
    this._pruneFinishedWasmHandles()
    while (this.activeEmitterCount > cap) {
      if (!this._evictOldestEmitter()) break
    }
    while (this.activeParticleCount > particleLimit && this.activeEmitterCount > 1) {
      if (!this._evictOldestEmitter()) break
    }
  }

  spawn(ability, originPosition, direction = new THREE.Vector3(0, 0, -1), { maxEmitters = 8, maxParticles = this.vramParticleCap } = {}) {
    if (!ability) return null
    const cap = Math.max(1, Number(maxEmitters) || 1)
    const particleLimit = Math.max(20, Number(maxParticles) || this.vramParticleCap)
    const rawBudget = Number(ability.compiledSpell?.vfx_threejs?.max_particles ?? (60 + (ability.tier || 1) * 35))
    const particleBudget = Math.max(10, Math.min(particleLimit, rawBudget))

    this._pruneFinishedWasmHandles()
    while (this.activeEmitterCount >= cap) {
      if (!this._evictOldestEmitter()) break
    }
    while (this.activeParticleCount + particleBudget > particleLimit && this.activeEmitterCount > 0) {
      if (!this._evictOldestEmitter()) break
    }

    const vfx = ability.vfx || {}
    const pathKey = EffekseerBridge._canonicalPath(vfx)
    const loaded = (pathKey && this._loadedEffectsByPath.get(pathKey)) || this._loadedEffectsByPath.get(ability.id)

    if (this.mode === 'wasm' && this.context && loaded?.kind === 'wasm' && loaded.effect) {
      const handle = this.context.play(loaded.effect, originPosition.x, originPosition.y, originPosition.z)
      if (handle) {
        if (typeof handle.setScale === 'function') {
          const s = Number(vfx.scale) || 1.0
          handle.setScale(s, s, s)
        }
        this._activeWasmHandles.push({ handle, particleBudget })
        return { kind: 'wasm', handle, particleBudget }
      }
    }

    const fallback = this._spawnFallbackEmitter(ability, originPosition, direction, particleBudget)
    this._activeFallbackEmitters.push(fallback)
    return fallback
  }

  _spawnFallbackEmitter(ability, originPosition, direction, particleBudget) {
    const vfx = ability.vfx || {}
    const colorHex = vfx.fallbackColor || ability.hud?.accentColor || '#38bdf8'
    const secondaryHex = ability.compiledSpell?.vfx_threejs?.secondary_color || ability.compiledSpell?.vfx_threejs?.core_color || '#FFF3CC'
    const color = new THREE.Color(colorHex)
    const kind = vfx.fallbackKind || 'shockwave_ring'
    const primitiveType =
      ability.vfxPrimitive ||
      (kind === 'atomic_beam'
        ? 'beam'
        : kind === 'projectile_orb'
          ? 'sphere'
          : kind === 'cosmic_streak'
            ? 'bolt'
            : kind === 'block_shield'
              ? 'block'
              : 'impact')
    const scale = Number(vfx.scale) || 1.0
    const durationSec = Math.max(0.25, (ability.durationMs || 1200) / 1000)

    const root = new THREE.Group()
    root.position.copy(originPosition)
    const dir = direction.clone().normalize()

    const makePrimitiveMat = (prim, opts = {}) => {
      if (this.styleAdapter) {
        return this.styleAdapter.createMaterial({
          primitiveType: prim,
          structuralProfile: ability.structuralProfile || {},
          kineticProfile: ability.kineticProfile || {},
          styleOverrides: ability.styleOverrides || {},
          primaryColor: colorHex,
          secondaryColor: secondaryHex,
          intensity: 0.9 + (ability.tier || 1) * 0.2,
          transparent: true,
          blending: opts.blending ?? THREE.NormalBlending,
          side: opts.side ?? THREE.DoubleSide,
          depthWrite: opts.depthWrite ?? true,
          opacity: opts.opacity ?? 0.94,
        })
      }
      return new THREE.MeshBasicMaterial({
        color,
        transparent: true,
        opacity: opts.opacity ?? 0.92,
        blending: opts.blending ?? THREE.AdditiveBlending,
        depthWrite: false,
        side: opts.side ?? THREE.DoubleSide,
      })
    }

    const meshes = []
    if (primitiveType === 'block') {
      const blockGeo = buildSpellPrimitiveGeometry('block', { scale, structuralProfile: ability.structuralProfile })
      const blockMat = makePrimitiveMat('block', { depthWrite: true, opacity: 0.96 })
      const block = new THREE.Mesh(blockGeo, blockMat)
      block.position.set(0, 0.45, 0)
      root.add(block)
      root.lookAt(originPosition.clone().add(dir))
      meshes.push(block)
    } else if (kind === 'atomic_beam' || primitiveType === 'beam') {
      const len = Math.min(24, Math.max(8, (ability.combat?.range || 40) * 0.2))
      const coreGeo = new THREE.CylinderGeometry(0.28 * scale * 0.45, 0.42 * scale * 0.45, len, 18, 8, true)
      coreGeo.rotateX(Math.PI / 2)
      coreGeo.translate(0, 0, len * 0.5)
      packStructMask(coreGeo, { silhouetteLock: 0.22, kineticEnergy: 0.9, seamHardness: 0.12, elementalPhase: 0.85 })
      const coreMat = makePrimitiveMat('beam', {
        blending: this.styleAdapter ? THREE.NormalBlending : THREE.AdditiveBlending,
        depthWrite: false,
        opacity: 0.9,
      })
      const core = new THREE.Mesh(coreGeo, coreMat)
      const innerGeo = new THREE.CylinderGeometry(0.11 * scale * 0.45, 0.16 * scale * 0.45, len, 12, 4, true)
      innerGeo.rotateX(Math.PI / 2)
      innerGeo.translate(0, 0, len * 0.5)
      packStructMask(innerGeo, { silhouetteLock: 0.4, kineticEnergy: 1.0, seamHardness: 0.2, elementalPhase: 1.0 })
      const innerMat = new THREE.MeshBasicMaterial({
        color: 0xffffff,
        transparent: true,
        opacity: 0.95,
        blending: THREE.AdditiveBlending,
        depthWrite: false,
        side: THREE.DoubleSide,
      })
      const inner = new THREE.Mesh(innerGeo, innerMat)
      root.add(core, inner)
      root.lookAt(originPosition.clone().add(dir))
      meshes.push(core, inner)
    } else if (kind === 'projectile_orb' || primitiveType === 'sphere') {
      const orbGeo = buildSpellPrimitiveGeometry('sphere', { scale: scale * 0.9, structuralProfile: ability.structuralProfile })
      const orbMat = makePrimitiveMat('sphere', { depthWrite: true, opacity: 0.96 })
      const haloGeo = new THREE.SphereGeometry(0.75 * scale, 16, 12)
      const haloMat = new THREE.MeshBasicMaterial({
        color: 0xffd166,
        transparent: true,
        opacity: 0.35,
        blending: THREE.AdditiveBlending,
        depthWrite: false,
      })
      const orb = new THREE.Mesh(orbGeo, orbMat)
      const halo = new THREE.Mesh(haloGeo, haloMat)
      root.add(orb, halo)
      meshes.push(orb, halo)
    } else if (kind === 'cosmic_streak' || primitiveType === 'bolt') {
      const boltGeo = buildSpellPrimitiveGeometry('bolt', { scale, structuralProfile: ability.structuralProfile })
      const boltMat = makePrimitiveMat('bolt', { depthWrite: true, opacity: 0.94 })
      const bolt = new THREE.Mesh(boltGeo, boltMat)
      const ringGeo = new THREE.TorusGeometry(0.65 * scale, 0.08, 10, 28)
      const ringMat = new THREE.MeshBasicMaterial({
        color: 0xe0f2fe,
        transparent: true,
        opacity: 0.8,
        blending: THREE.AdditiveBlending,
        depthWrite: false,
      })
      const ring = new THREE.Mesh(ringGeo, ringMat)
      root.add(bolt, ring)
      root.lookAt(originPosition.clone().add(dir))
      meshes.push(bolt, ring)
    } else {
      const ringGeo = buildSpellPrimitiveGeometry('impact', { scale, structuralProfile: ability.structuralProfile })
      const ringMat = makePrimitiveMat('impact', { depthWrite: false, opacity: 0.92 })
      const ring = new THREE.Mesh(ringGeo, ringMat)
      ring.position.y = 0.08
      root.add(ring)
      meshes.push(ring)
    }

    this._fallbackGroup.add(root)
    return {
      kind: 'fallback',
      fallbackKind: kind,
      primitiveType,
      abilityId: ability.id,
      root,
      meshes,
      direction: dir,
      elapsed: 0,
      duration: durationSec,
      baseScale: scale,
      particleBudget,
    }
  }

  update(deltaSec, camera) {
    const dt = Math.min(0.1, Math.max(0, Number(deltaSec) || 0))
    if (this.mode === 'wasm' && this.context) {
      if (camera) {
        this.context.setProjectionMatrix(camera.projectionMatrix.elements)
        this.context.setCameraMatrix(camera.matrixWorldInverse.elements)
      }
      this.context.update(dt * 60.0)
    }

    for (let i = this._activeFallbackEmitters.length - 1; i >= 0; i -= 1) {
      const em = this._activeFallbackEmitters[i]
      em.elapsed += dt
      const p = Math.min(1, em.elapsed / em.duration)
      const fade = 1 - Math.max(0, (p - 0.65) / 0.35)

      if (em.primitiveType === 'block') {
        const snapIn = Math.min(1, p * 5.0)
        em.root.scale.set(em.baseScale * snapIn, em.baseScale * snapIn, em.baseScale)
      } else if (em.fallbackKind === 'shockwave_ring') {
        const s = em.baseScale * (0.6 + p * 4.4)
        em.root.scale.set(s, 1, s)
      } else if (em.fallbackKind === 'projectile_orb') {
        em.root.position.addScaledVector(em.direction, dt * 11.5)
        const pulse = 1 + Math.sin(em.elapsed * 24) * 0.14
        em.root.scale.setScalar(pulse)
      } else if (em.fallbackKind === 'cosmic_streak') {
        em.root.position.addScaledVector(em.direction, dt * 16.0)
        em.root.rotation.z += dt * 7.5
      } else if (em.fallbackKind === 'atomic_beam') {
        const pulse = 0.85 + Math.sin(em.elapsed * 32) * 0.25
        em.root.scale.set(pulse, pulse, 0.25 + Math.min(1, p * 3.0) * 0.75)
      }

      for (const mesh of em.meshes) {
        if (mesh.material?.uniforms?.uLifecyclePhase) {
          mesh.material.uniforms.uLifecyclePhase.value = p
        }
        if (mesh.material?.uniforms?.uOpacity) {
          mesh.material.uniforms.uOpacity.value = Math.max(0, fade * 0.94)
        } else if (mesh.material) {
          mesh.material.opacity = Math.max(0, fade * 0.92)
        }
      }

      if (em.elapsed >= em.duration) {
        this._disposeFallback(em)
        this._activeFallbackEmitters.splice(i, 1)
      }
    }
  }

  /**
   * Executes Effekseer draw pass and GUARANTEES `renderer.resetState()` runs
   * immediately afterward so Three.js WebGL2 state stays intact.
   */
  draw(camera = null) {
    if (this.mode === 'wasm' && this.context) {
      try {
        if (camera) {
          this.context.setProjectionMatrix(camera.projectionMatrix.elements)
          this.context.setCameraMatrix(camera.matrixWorldInverse.elements)
        }
        this.context.draw()
        this.drawCount += 1
      } finally {
        this.renderer.resetState()
        this.resetStateCount += 1
      }
      return { drewWasm: true, resetStateCount: this.resetStateCount }
    }

    if (this._activeFallbackEmitters.length > 0) {
      this.drawCount += 1
      this.renderer.resetState()
      this.resetStateCount += 1
    }
    return { drewWasm: false, resetStateCount: this.resetStateCount }
  }

  /**
   * Diagnostic state-isolation proof: mutates destructive WebGL2 state
   * (viewport, scissor, colorMask, depth test, program, texture unit) via a
   * simulated raw Effekseer draw pass and optionally restores via resetState().
   */
  corruptRawWebGLState() {
    const gl = typeof this.renderer.getContext === 'function' ? this.renderer.getContext() : null
    if (!gl) return false
    gl.useProgram(null)
    gl.disable(gl.DEPTH_TEST)
    gl.enable(gl.SCISSOR_TEST)
    gl.scissor(0, 0, 8, 8)
    gl.viewport(0, 0, 8, 8)
    gl.colorMask(false, false, false, false)
    gl.enable(gl.BLEND)
    gl.blendFunc(gl.SRC_ALPHA, gl.ONE)
    gl.activeTexture(gl.TEXTURE7)
    gl.bindTexture(gl.TEXTURE_2D, null)
    return true
  }

  verifyStateIsolation(scene = this.scene, camera = null) {
    const gl = typeof this.renderer.getContext === 'function' ? this.renderer.getContext() : null
    if (!gl) {
      this.renderer.resetState()
      this.resetStateCount += 1
      return { ok: true, webglTested: false, resetStateCount: this.resetStateCount }
    }

    if (!scene || !camera) {
      try {
        this.corruptRawWebGLState()
      } finally {
        this.renderer.resetState()
        this.resetStateCount += 1
      }
      const err = gl.getError()
      return { ok: err === gl.NO_ERROR, webglTested: true, pixelVerified: false, glError: err, resetStateCount: this.resetStateCount }
    }

    const w = gl.drawingBufferWidth
    const h = gl.drawingBufferHeight
    const sampleSize = Math.min(64, w, h)
    const sx = Math.max(0, Math.floor((w - sampleSize) / 2))
    const sy = Math.max(0, Math.floor((h - sampleSize) / 2))
    const readSample = () => {
      const buf = new Uint8Array(sampleSize * sampleSize * 4)
      gl.readPixels(sx, sy, sampleSize, sampleSize, gl.RGBA, gl.UNSIGNED_BYTE, buf)
      return buf
    }
    const meanAbsDiff = (a, b) => {
      let sum = 0
      for (let i = 0; i < a.length; i += 1) sum += Math.abs(a[i] - b[i])
      return sum / Math.max(1, a.length)
    }

    // 1. Clean reference render
    this.renderer.resetState()
    this.renderer.render(scene, camera)
    const refPixels = readSample()

    // 2. Negative control: corrupt GL state WITHOUT calling renderer.resetState()
    //    (clear buffer to black first with colorMask enabled, then corrupt colorMask/scissor/viewport)
    this.corruptRawWebGLState()
    // Three.js cached state still thinks colorMask=(true,true,true,true) & scissor=false,
    // so rendering directly without resetState() fails to overwrite the corrupted state!
    gl.disable(gl.SCISSOR_TEST)
    gl.colorMask(true, true, true, true)
    gl.clearColor(0, 0, 0, 1)
    gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT)
    this.corruptRawWebGLState()
    this.renderer.render(scene, camera)
    const brokenPixels = readSample()
    const negativeDiff = meanAbsDiff(refPixels, brokenPixels)

    // 3. Positive proof: run destructive corruption inside a mocked Effekseer context.draw()
    //    through this.draw(camera) which enforces renderer.resetState() in finally!
    const prevMode = this.mode
    const prevContext = this.context
    try {
      this.mode = 'wasm'
      this.context = {
        setProjectionMatrix: () => {},
        setCameraMatrix: () => {},
        draw: () => {
          this.corruptRawWebGLState()
        },
      }
      this.draw(camera)
    } finally {
      this.mode = prevMode
      this.context = prevContext
    }

    this.renderer.render(scene, camera)
    const recoveredPixels = readSample()
    const recoveredDiff = meanAbsDiff(refPixels, recoveredPixels)
    const err = gl.getError()

    return {
      ok: err === gl.NO_ERROR && negativeDiff > 1.0 && recoveredDiff < 0.5,
      webglTested: true,
      pixelVerified: true,
      negativeDiff: Number(negativeDiff.toFixed(3)),
      recoveredDiff: Number(recoveredDiff.toFixed(3)),
      glError: err,
      resetStateCount: this.resetStateCount,
    }
  }

  _disposeFallback(emitter) {
    if (emitter.root && emitter.root.parent) {
      emitter.root.parent.remove(emitter.root)
    }
    for (const mesh of emitter.meshes || []) {
      mesh.geometry?.dispose?.()
      mesh.material?.dispose?.()
    }
  }

  dispose() {
    while (this._activeFallbackEmitters.length > 0) {
      this._disposeFallback(this._activeFallbackEmitters.pop())
    }
    while (this._activeWasmHandles.length > 0) {
      const item = this._activeWasmHandles.pop()
      try {
        item.handle?.stop?.()
      } catch {
        // ignore
      }
    }
    if (this._fallbackGroup.parent) {
      this._fallbackGroup.parent.remove(this._fallbackGroup)
    }
    if (this.context && typeof this.context.stopAll === 'function') {
      this.context.stopAll()
    }
    this._loadedEffectsByPath.clear()
  }
}
