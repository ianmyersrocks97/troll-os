/**
 * EscalationGovernor: monitors rolling frame time and dynamically throttles
 * shader resolution scale, half-res forcing, and concurrent particle/ultimate
 * budgets when FPS drops below the 55 FPS guard (frame time > ~18.18ms) or
 * target budget (16.67ms / 60 FPS).
 */
export class EscalationGovernor {
  constructor({
    targetFps = 60,
    throttleFps = 55,
    recoverFps = 58,
    windowSize = 30,
    minShaderScale = 0.5,
    maxConcurrentEmitters = 8,
    maxConcurrentUltimates = 2,
    throttleHoldMs = 450,
    recoverHoldMs = 1500,
  } = {}) {
    this.targetFps = targetFps
    this.throttleFps = throttleFps
    this.recoverFps = recoverFps
    this.windowSize = Math.max(4, windowSize)
    this.minShaderScale = minShaderScale
    this.baseMaxEmitters = maxConcurrentEmitters
    this.baseMaxUltimates = maxConcurrentUltimates
    this.throttleHoldMs = throttleHoldMs
    this.recoverHoldMs = recoverHoldMs

    this._samples = []
    this._sampleSum = 0
    this._sampleIndex = 0
    this._belowMs = 0
    this._aboveMs = 0

    this.level = 'NORMAL' // NORMAL | THROTTLED | CRITICAL
    this.shaderResolutionScale = 1.0
    this.forceHalfResShaders = false
    this.maxConcurrentEmitters = maxConcurrentEmitters
    this.maxConcurrentUltimates = maxConcurrentUltimates
    this.fps = targetFps
    this.avgFrameMs = 1000 / targetFps
  }

  /**
   * Record one frame delta in milliseconds and update governor state.
   */
  recordFrame(deltaMs) {
    if (!Number.isFinite(deltaMs) || deltaMs <= 0) {
      return this.getSnapshot()
    }
    const clampedMs = Math.min(250, Math.max(1, deltaMs))

    if (this._samples.length < this.windowSize) {
      this._samples.push(clampedMs)
      this._sampleSum += clampedMs
    } else {
      this._sampleSum -= this._samples[this._sampleIndex]
      this._samples[this._sampleIndex] = clampedMs
      this._sampleSum += clampedMs
      this._sampleIndex = (this._sampleIndex + 1) % this.windowSize
    }

    this.avgFrameMs = this._sampleSum / this._samples.length
    this.fps = 1000 / Math.max(1, this.avgFrameMs)

    if (this.fps < this.throttleFps) {
      this._belowMs += clampedMs
      this._aboveMs = 0
      if (this._belowMs >= this.throttleHoldMs) {
        this._stepDown()
        this._belowMs = 0
      }
    } else if (this.fps >= this.recoverFps) {
      this._aboveMs += clampedMs
      this._belowMs = 0
      if (this._aboveMs >= this.recoverHoldMs) {
        this._stepUp()
        this._aboveMs = 0
      }
    } else {
      this._belowMs = Math.max(0, this._belowMs - clampedMs * 0.5)
      this._aboveMs = Math.max(0, this._aboveMs - clampedMs * 0.5)
    }

    return this.getSnapshot()
  }

  _stepDown() {
    if (this.level === 'NORMAL') {
      this.level = 'THROTTLED'
      this.shaderResolutionScale = Math.max(this.minShaderScale, 0.75)
      this.forceHalfResShaders = true
      this.maxConcurrentEmitters = Math.max(2, Math.floor(this.baseMaxEmitters * 0.5))
      this.maxConcurrentUltimates = 1
    } else if (this.level === 'THROTTLED') {
      this.level = 'CRITICAL'
      this.shaderResolutionScale = this.minShaderScale
      this.forceHalfResShaders = true
      this.maxConcurrentEmitters = Math.max(1, Math.floor(this.baseMaxEmitters * 0.25))
      this.maxConcurrentUltimates = 1
    }
  }

  _stepUp() {
    if (this.level === 'CRITICAL') {
      this.level = 'THROTTLED'
      this.shaderResolutionScale = Math.max(this.minShaderScale, 0.75)
      this.forceHalfResShaders = true
      this.maxConcurrentEmitters = Math.max(2, Math.floor(this.baseMaxEmitters * 0.5))
      this.maxConcurrentUltimates = 1
    } else if (this.level === 'THROTTLED') {
      this.level = 'NORMAL'
      this.shaderResolutionScale = 1.0
      this.forceHalfResShaders = false
      this.maxConcurrentEmitters = this.baseMaxEmitters
      this.maxConcurrentUltimates = this.baseMaxUltimates
    }
  }

  shouldUseHalfRes(ability) {
    return Boolean(this.forceHalfResShaders || ability?.ultimateShader?.halfRes)
  }

  effectiveShaderScale(ability) {
    if (this.shouldUseHalfRes(ability)) {
      return Math.min(this.shaderResolutionScale, 0.5)
    }
    return this.shaderResolutionScale
  }

  canSpawnEmitter(activeCount) {
    return activeCount < this.maxConcurrentEmitters
  }

  canSpawnUltimate(activeCount) {
    return activeCount < this.maxConcurrentUltimates
  }

  getSnapshot() {
    return {
      level: this.level,
      fps: Number(this.fps.toFixed(1)),
      avgFrameMs: Number(this.avgFrameMs.toFixed(2)),
      shaderResolutionScale: this.shaderResolutionScale,
      forceHalfResShaders: this.forceHalfResShaders,
      maxConcurrentEmitters: this.maxConcurrentEmitters,
      maxConcurrentUltimates: this.maxConcurrentUltimates,
    }
  }
}
