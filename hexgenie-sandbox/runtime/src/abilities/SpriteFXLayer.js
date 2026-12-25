/**
 * SpriteFXLayer: loads OpenFX-format PNG sprite sheets + JSON atlases and
 * renders 2D hit-spark bursts and radial cooldown HUD badges on an overlay
 * canvas without touching the WebGL2 state.
 */
export class SpriteFXLayer {
  constructor(canvas = null, { fetchImpl = globalThis.fetch?.bind(globalThis) } = {}) {
    this.canvas = canvas
    this.ctx = canvas && typeof canvas.getContext === 'function' ? canvas.getContext('2d') : null
    this._fetch = fetchImpl
    this._atlases = new Map()
    this._images = new Map()
    this._sparks = []
    this._cooldowns = new Map()
  }

  async loadAtlas(atlasKey, sheetUrl = null, atlasFetchUrl = null) {
    if (!atlasKey) return null
    if (this._atlases.has(atlasKey)) return this._atlases.get(atlasKey)

    let atlas = null
    if (typeof this._fetch === 'function') {
      try {
        const res = await this._fetch(atlasFetchUrl || atlasKey)
        if (res.ok) {
          atlas = await res.json()
        }
      } catch {
        atlas = null
      }
    }

    if (!atlas || typeof atlas !== 'object' || !atlas.frames) {
      return null
    }
    this._atlases.set(atlasKey, atlas)

    const canonicalSheetKey = atlas.meta?.image || sheetUrl
    const imgUrl = sheetUrl || atlas.meta?.image
    if (imgUrl && typeof Image !== 'undefined' && !this._images.has(canonicalSheetKey)) {
      await new Promise(resolve => {
        const img = new Image()
        img.onload = () => {
          this._images.set(canonicalSheetKey, img)
          if (imgUrl !== canonicalSheetKey) this._images.set(imgUrl, img)
          resolve()
        }
        img.onerror = () => resolve()
        img.src = imgUrl
      })
    }

    return atlas
  }

  getFrame(atlasPath, key) {
    const atlas = this._atlases.get(atlasPath)
    if (!atlas?.frames || !key) return null
    return atlas.frames[key] || null
  }

  spawnHitSpark({ atlasPath, sheetPath, frameKey, x = 0.5, y = 0.45, color = '#fbbf24', scale = 1.4, durationSec = 0.45 } = {}) {
    const spark = {
      atlasPath,
      sheetPath,
      frameKey,
      x,
      y,
      color,
      scale,
      elapsed: 0,
      duration: Math.max(0.15, durationSec),
    }
    this._sparks.push(spark)
    if (this._sparks.length > 24) {
      this._sparks.shift()
    }
    return spark
  }

  setCooldownState(abilityId, { remainingMs = 0, totalMs = 1000, iconAtlas = null, iconSheet = null, iconKey = null, color = '#38bdf8', tier = 1 } = {}) {
    this._cooldowns.set(abilityId, {
      remainingMs: Math.max(0, remainingMs),
      totalMs: Math.max(1, totalMs),
      iconAtlas,
      iconSheet,
      iconKey,
      color,
      tier,
    })
  }

  resize(width, height) {
    if (!this.canvas) return
    const w = Math.max(2, Math.floor(width))
    const h = Math.max(2, Math.floor(height))
    if (this.canvas.width !== w || this.canvas.height !== h) {
      this.canvas.width = w
      this.canvas.height = h
    }
  }

  update(deltaSec) {
    const dt = Math.min(0.1, Math.max(0, Number(deltaSec) || 0))
    for (let i = this._sparks.length - 1; i >= 0; i -= 1) {
      this._sparks[i].elapsed += dt
      if (this._sparks[i].elapsed >= this._sparks[i].duration) {
        this._sparks.splice(i, 1)
      }
    }
  }

  render() {
    if (!this.ctx || !this.canvas) return
    const { width, height } = this.canvas
    const ctx = this.ctx
    ctx.clearRect(0, 0, width, height)

    // 1. Render active 2D hit-sparks
    for (const spark of this._sparks) {
      const p = Math.min(1, spark.elapsed / spark.duration)
      const alpha = 1 - p
      const px = spark.x * width
      const py = spark.y * height
      const size = 64 * spark.scale * (0.75 + p * 0.9)

      const frameEntry = this.getFrame(spark.atlasPath, spark.frameKey)
      const img = this._images.get(spark.sheetPath)

      ctx.save()
      ctx.globalAlpha = Math.max(0, alpha)
      if (frameEntry?.frame && img) {
        const { x, y, w, h } = frameEntry.frame
        ctx.imageSmoothingEnabled = false
        ctx.drawImage(img, x, y, w, h, px - size * 0.5, py - size * 0.5, size, size)
      } else {
        // Crisp starburst fallback when sprite sheet is unavailable
        ctx.translate(px, py)
        ctx.strokeStyle = spark.color
        ctx.lineWidth = 3
        for (let r = 0; r < 8; r += 1) {
          const angle = (r * Math.PI) / 4 + p * 0.5
          ctx.beginPath()
          ctx.moveTo(Math.cos(angle) * size * 0.12, Math.sin(angle) * size * 0.12)
          ctx.lineTo(Math.cos(angle) * size * 0.48, Math.sin(angle) * size * 0.48)
          ctx.stroke()
        }
      }
      ctx.restore()
    }

    // 2. Render radial ability icon & cooldown strip above hotbar
    const entries = Array.from(this._cooldowns.entries()).sort((a, b) => a[1].tier - b[1].tier)
    if (entries.length === 0) return

    const iconSize = 44
    const gap = 16
    const totalW = entries.length * iconSize + (entries.length - 1) * gap
    const startX = (width - totalW) * 0.5
    const y = Math.max(12, height - 150)

    entries.forEach(([, cd], idx) => {
      const x = startX + idx * (iconSize + gap)
      const cx = x + iconSize * 0.5
      const cy = y + iconSize * 0.5
      const frameEntry = this.getFrame(cd.iconAtlas, cd.iconKey)
      const img = this._images.get(cd.iconSheet)

      ctx.save()
      ctx.fillStyle = 'rgba(10, 14, 30, 0.85)'
      ctx.beginPath()
      ctx.arc(cx, cy, iconSize * 0.54, 0, Math.PI * 2)
      ctx.fill()

      if (frameEntry?.frame && img) {
        ctx.save()
        ctx.beginPath()
        ctx.arc(cx, cy, iconSize * 0.46, 0, Math.PI * 2)
        ctx.clip()
        ctx.imageSmoothingEnabled = false
        const { x: fx, y: fy, w: fw, h: fh } = frameEntry.frame
        ctx.drawImage(img, fx, fy, fw, fh, cx - iconSize * 0.46, cy - iconSize * 0.46, iconSize * 0.92, iconSize * 0.92)
        ctx.restore()
      }

      if (cd.remainingMs > 0) {
        const frac = Math.min(1, cd.remainingMs / cd.totalMs)
        ctx.fillStyle = 'rgba(2, 6, 23, 0.62)'
        ctx.beginPath()
        ctx.moveTo(cx, cy)
        ctx.arc(cx, cy, iconSize * 0.5, -Math.PI / 2, -Math.PI / 2 + Math.PI * 2 * frac)
        ctx.closePath()
        ctx.fill()
      }

      ctx.strokeStyle = cd.remainingMs > 0 ? 'rgba(148,163,184,0.5)' : cd.color
      ctx.lineWidth = 2.5
      ctx.beginPath()
      ctx.arc(cx, cy, iconSize * 0.52, 0, Math.PI * 2)
      ctx.stroke()
      ctx.restore()
    })
  }

  get activeSparkCount() {
    return this._sparks.length
  }

  get loadedAtlasCount() {
    return this._atlases.size
  }

  get cooldownEntryCount() {
    return this._cooldowns.size
  }

  dispose() {
    this._sparks.length = 0
    this._cooldowns.clear()
    this._atlases.clear()
    this._images.clear()
  }
}
