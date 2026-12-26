import * as THREE from 'three'

const DEFAULT_VERTEX_SHADER = /* glsl */ `
varying vec2 vUv;
void main() {
  vUv = uv;
  gl_Position = vec4(position.xy, 0.0, 1.0);
}
`

const FALLBACK_FRAGMENT_SHADER = /* glsl */ `
uniform float uTime;
uniform vec2 uResolution;
uniform float uIntensity;
uniform vec2 uOrigin;
uniform float uProgress;
uniform vec3 uColor;
varying vec2 vUv;

void main() {
  vec2 p = vUv - uOrigin;
  float aspect = uResolution.x / max(1.0, uResolution.y);
  p.x *= aspect;
  float d = length(p);
  float delta = (d - mix(0.05, 0.45, uProgress)) / 0.04;
  float ring = exp(-(delta * delta));
  float fade = smoothstep(0.0, 0.1, uProgress) * (1.0 - smoothstep(0.75, 1.0, uProgress));
  gl_FragColor = vec4(uColor * 1.4, clamp(ring * fade * uIntensity, 0.0, 1.0));
}
`

const COMPOSITE_VERTEX_SHADER = /* glsl */ `
varying vec2 vUv;
void main() {
  vUv = uv;
  gl_Position = vec4(position.xy, 0.0, 1.0);
}
`

const COMPOSITE_FRAGMENT_SHADER = /* glsl */ `
uniform sampler2D tDiffuse;
varying vec2 vUv;
void main() {
  gl_FragColor = texture2D(tDiffuse, vUv);
}
`

function quantizeScale(scale) {
  const s = Number(scale) || 1.0
  if (s <= 0.55) return 0.5
  if (s <= 0.85) return 0.75
  return 1.0
}

/**
 * ShaderVFXRegistry: wraps VFX Forge / procedural GLSL fragment shaders into
 * reusable THREE.ShaderMaterial presets with standardized uniforms:
 *   uTime, uResolution, uIntensity, uOrigin, uProgress, uColor
 * Supports half-resolution offscreen render targets with premultiplied additive
 * parity (alpha applied once) and per-resolution RT caching (zero thrashing).
 */
export class ShaderVFXRegistry {
  constructor(renderer, { fetchImpl = globalThis.fetch?.bind(globalThis), maxCachedTargets = 4 } = {}) {
    this.renderer = renderer
    this._fetch = fetchImpl
    this._maxCachedTargets = Math.max(2, maxCachedTargets)
    this._sources = new Map()
    this._materials = new Map()
    this._activePasses = []

    this._orthoCamera = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1)
    this._quadGeo = new THREE.PlaneGeometry(2, 2)

    this._fxScene = new THREE.Scene()
    this._fxMesh = new THREE.Mesh(this._quadGeo, new THREE.MeshBasicMaterial())
    this._fxMesh.frustumCulled = false
    this._fxScene.add(this._fxMesh)

    // Premultiplied additive composite (One + One): the half-res shader pass
    // already multiplied src.rgb by src.a into a (0,0,0,0)-cleared target, so
    // compositing with One/One matches full-res AdditiveBlending brightness.
    this._compositeScene = new THREE.Scene()
    this._compositeMat = new THREE.ShaderMaterial({
      vertexShader: COMPOSITE_VERTEX_SHADER,
      fragmentShader: COMPOSITE_FRAGMENT_SHADER,
      uniforms: { tDiffuse: { value: null } },
      transparent: true,
      depthTest: false,
      depthWrite: false,
      blending: THREE.CustomBlending,
      blendEquation: THREE.AddEquation,
      blendSrc: THREE.OneFactor,
      blendDst: THREE.OneFactor,
      blendSrcAlpha: THREE.OneFactor,
      blendDstAlpha: THREE.OneFactor,
    })
    this._compositeMesh = new THREE.Mesh(this._quadGeo, this._compositeMat)
    this._compositeMesh.frustumCulled = false
    this._compositeScene.add(this._compositeMesh)

    this._targetCache = new Map()
    this.targetAllocationCount = 0
  }

  registerShaderSource(shaderId, fragmentSource) {
    if (!shaderId || typeof fragmentSource !== 'string' || !fragmentSource.trim()) {
      throw new Error(`Invalid shader registration for ${shaderId}`)
    }
    this._sources.set(shaderId, fragmentSource)
    if (this._materials.has(shaderId)) {
      this._materials.get(shaderId).dispose()
      this._materials.delete(shaderId)
    }
  }

  async preloadShader(shaderId, shaderPath) {
    if (!shaderId) return null
    if (this._materials.has(shaderId)) return this._materials.get(shaderId)

    let fragmentShader = this._sources.get(shaderId) || null
    if (!fragmentShader && shaderPath && typeof this._fetch === 'function') {
      try {
        const res = await this._fetch(shaderPath)
        if (res.ok) {
          fragmentShader = await res.text()
          this._sources.set(shaderId, fragmentShader)
        }
      } catch {
        fragmentShader = null
      }
    }

    const material = this._createMaterial(fragmentShader || FALLBACK_FRAGMENT_SHADER)
    this._materials.set(shaderId, material)
    return material
  }

  _createMaterial(fragmentShader) {
    return new THREE.ShaderMaterial({
      vertexShader: DEFAULT_VERTEX_SHADER,
      fragmentShader,
      uniforms: {
        uTime: { value: 0 },
        uResolution: { value: new THREE.Vector2(1280, 720) },
        uIntensity: { value: 1.0 },
        uOrigin: { value: new THREE.Vector2(0.5, 0.5) },
        uProgress: { value: 0 },
        uColor: { value: new THREE.Color('#38bdf8') },
        uStageAura: { value: 0 },
        uStageConstruct: { value: 0 },
        uStageSlash: { value: 0 },
        uStageBeam: { value: 0 },
        uStageBurst: { value: 0 },
      },
      transparent: true,
      depthTest: false,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
    })
  }

  get activeCount() {
    return this._activePasses.length
  }

  enforceCap(maxUltimates) {
    const cap = Math.max(0, Number(maxUltimates) || 0)
    while (this._activePasses.length > cap) {
      this._activePasses.shift()
    }
  }

  trigger(ability, { originUv = new THREE.Vector2(0.5, 0.5), governor = null } = {}) {
    const cfg = ability?.ultimateShader
    if (!cfg?.enabled || !cfg.shaderId) return null

    const cap = Math.max(1, governor?.maxConcurrentUltimates ?? 2)
    while (this._activePasses.length >= cap) {
      this._activePasses.shift()
    }

    const material =
      this._materials.get(cfg.shaderId) ||
      this._createMaterial(this._sources.get(cfg.shaderId) || FALLBACK_FRAGMENT_SHADER)
    this._materials.set(cfg.shaderId, material)

    const rawScale = governor ? governor.effectiveShaderScale(ability) : cfg.halfRes ? 0.5 : 1.0
    const pass = {
      abilityId: ability.id,
      shaderId: cfg.shaderId,
      material,
      elapsed: 0,
      duration: Math.max(0.25, (ability.durationMs || 1500) / 1000),
      intensity: Number(cfg.intensity) || 1.0,
      halfRes: governor ? governor.shouldUseHalfRes(ability) : Boolean(cfg.halfRes),
      scale: quantizeScale(rawScale),
      origin: originUv.clone(),
      color: new THREE.Color(ability.hud?.accentColor || ability.vfx?.fallbackColor || '#38bdf8'),
    }
    this._activePasses.push(pass)
    return pass
  }

  update(deltaSec, governor = null) {
    const dt = Math.min(0.1, Math.max(0, Number(deltaSec) || 0))
    for (let i = this._activePasses.length - 1; i >= 0; i -= 1) {
      const pass = this._activePasses[i]
      pass.elapsed += dt
      if (governor) {
        pass.halfRes = pass.halfRes || governor.forceHalfResShaders
        pass.scale = quantizeScale(Math.min(pass.scale, governor.shaderResolutionScale))
      }
      if (pass.elapsed >= pass.duration) {
        this._activePasses.splice(i, 1)
      }
    }
    if (governor) {
      this.enforceCap(governor.maxConcurrentUltimates)
    }
  }

  _getCachedTarget(width, height, scale) {
    const qScale = quantizeScale(scale)
    const w = Math.max(64, Math.round(width * qScale))
    const h = Math.max(64, Math.round(height * qScale))
    const key = `${w}x${h}`
    if (this._targetCache.has(key)) {
      const rt = this._targetCache.get(key)
      this._targetCache.delete(key)
      this._targetCache.set(key, rt)
      return rt
    }

    while (this._targetCache.size >= this._maxCachedTargets) {
      const oldestKey = this._targetCache.keys().next().value
      const oldestRt = this._targetCache.get(oldestKey)
      oldestRt?.dispose?.()
      this._targetCache.delete(oldestKey)
    }

    const rt = new THREE.WebGLRenderTarget(w, h, {
      minFilter: THREE.LinearFilter,
      magFilter: THREE.LinearFilter,
      format: THREE.RGBAFormat,
      depthBuffer: false,
      stencilBuffer: false,
    })
    this._targetCache.set(key, rt)
    this.targetAllocationCount += 1
    return rt
  }

  render(viewportWidth, viewportHeight, stageWeights = null) {
    if (!this.renderer || this._activePasses.length === 0) return { rendered: 0, halfResPasses: 0 }

    const prevAutoClear = this.renderer.autoClear
    const prevTarget = this.renderer.getRenderTarget()
    const prevClearColor = new THREE.Color()
    const hasClearApi =
      typeof this.renderer.getClearColor === 'function' &&
      typeof this.renderer.getClearAlpha === 'function' &&
      typeof this.renderer.setClearColor === 'function'
    let prevClearAlpha = 1
    if (hasClearApi) {
      this.renderer.getClearColor(prevClearColor)
      prevClearAlpha = this.renderer.getClearAlpha()
    }
    let halfResPasses = 0

    try {
      this.renderer.autoClear = false
      for (const pass of this._activePasses) {
        const progress = Math.min(1, pass.elapsed / pass.duration)
        const u = pass.material.uniforms
        u.uTime.value = pass.elapsed
        u.uProgress.value = progress
        u.uIntensity.value = pass.intensity
        u.uOrigin.value.copy(pass.origin)
        u.uColor.value.copy(pass.color)
        if (u.uStageAura && stageWeights) {
          u.uStageAura.value = stageWeights.aura ?? 0
          u.uStageConstruct.value = stageWeights.construct ?? 0
          u.uStageSlash.value = stageWeights.slash ?? 0
          u.uStageBeam.value = stageWeights.beam ?? 0
          u.uStageBurst.value = stageWeights.burst ?? 0
        }

        this._fxMesh.material = pass.material

        if (pass.halfRes) {
          const rt = this._getCachedTarget(viewportWidth, viewportHeight, pass.scale)
          u.uResolution.value.set(rt.width, rt.height)
          this.renderer.setRenderTarget(rt)
          if (hasClearApi) {
            this.renderer.setClearColor(0x000000, 0)
          }
          this.renderer.clear(true, false, false)
          this.renderer.render(this._fxScene, this._orthoCamera)

          this.renderer.setRenderTarget(prevTarget)
          this._compositeMat.uniforms.tDiffuse.value = rt.texture
          this.renderer.render(this._compositeScene, this._orthoCamera)
          halfResPasses += 1
        } else {
          u.uResolution.value.set(viewportWidth, viewportHeight)
          this.renderer.setRenderTarget(prevTarget)
          this.renderer.render(this._fxScene, this._orthoCamera)
        }
      }
    } finally {
      this.renderer.setRenderTarget(prevTarget)
      if (hasClearApi) {
        this.renderer.setClearColor(prevClearColor, prevClearAlpha)
      }
      this.renderer.autoClear = prevAutoClear
    }

    return { rendered: this._activePasses.length, halfResPasses }
  }

  dispose() {
    for (const mat of this._materials.values()) {
      mat.dispose()
    }
    this._materials.clear()
    this._sources.clear()
    this._activePasses.length = 0
    for (const rt of this._targetCache.values()) {
      rt?.dispose?.()
    }
    this._targetCache.clear()
    this._quadGeo.dispose()
    this._compositeMat.dispose()
  }
}
