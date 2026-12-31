import * as THREE from 'three'
import { compiledSpellToAbility } from '../magic/spell_compiler.js'

const SAFE_ASSET_RE = /^\/assets\/[A-Za-z0-9/_-]+\.[A-Za-z0-9]+$/
const ABILITY_ID_RE = /^[a-z0-9_]{3,64}$/

export function resolveAssetUrl(assetPath) {
  if (!assetPath || typeof assetPath !== 'string') return assetPath
  if (assetPath.startsWith('/assets/') && typeof globalThis.document?.baseURI === 'string') {
    try {
      return new URL(assetPath.slice(1), globalThis.document.baseURI).href
    } catch {
      return `.${assetPath}`
    }
  }
  return assetPath
}

export function validateManifest(manifest) {
  const errors = []
  if (!manifest || typeof manifest !== 'object') {
    return { valid: false, errors: ['Manifest must be a JSON object'] }
  }
  if (typeof manifest.version !== 'string' || !manifest.version.trim()) {
    errors.push('Manifest missing version string')
  }
  if (!Array.isArray(manifest.abilities) || manifest.abilities.length === 0) {
    errors.push('Manifest must contain a non-empty abilities array')
    return { valid: false, errors }
  }

  const seenIds = new Set()
  for (const [idx, ab] of manifest.abilities.entries()) {
    const prefix = `abilities[${idx}]`
    if (!ab || typeof ab !== 'object') {
      errors.push(`${prefix} must be an object`)
      continue
    }
    if (!ABILITY_ID_RE.test(String(ab.id || ''))) {
      errors.push(`${prefix}.id invalid: ${ab.id}`)
    } else if (seenIds.has(ab.id)) {
      errors.push(`Duplicate ability id: ${ab.id}`)
    } else {
      seenIds.add(ab.id)
    }

    if (![1, 2, 3, 4].includes(ab.tier)) {
      errors.push(`${prefix}.tier must be 1..4`)
    }
    if (!Number.isFinite(ab.cooldownMs) || ab.cooldownMs < 250) {
      errors.push(`${prefix}.cooldownMs must be >= 250`)
    }

    const assetFields = [
      ab.animation?.clip,
      ab.vfx?.path,
      ab.ultimateShader?.shaderPath,
      ab.hud?.iconSheet,
      ab.hud?.iconAtlas,
      ab.hud?.hitSparkSheet,
      ab.hud?.hitSparkAtlas,
    ].filter(Boolean)

    for (const path of assetFields) {
      if (typeof path !== 'string' || path.includes('..') || !SAFE_ASSET_RE.test(path)) {
        errors.push(`${prefix} unsafe asset path: ${path}`)
      }
    }
  }

  return { valid: errors.length === 0, errors }
}

/**
 * Computes exact per-tick integer damages so that the sum across all ticks
 * matches `totalDamage` when present (and stays strictly 0 when totalDamage === 0).
 */
function buildTickDamageSchedule(combat, durationMs, tickIntervalMs) {
  const tickCount = Math.max(1, Math.floor(durationMs / tickIntervalMs) + 1)
  if (Number.isFinite(combat?.totalDamage)) {
    const total = Math.max(0, Math.round(combat.totalDamage))
    if (total === 0) {
      return Array(tickCount).fill(0)
    }
    const base = Math.floor(total / tickCount)
    const remainder = total - base * tickCount
    return Array.from({ length: tickCount }, (_, i) => base + (i < remainder ? 1 : 0))
  }
  const perTick = Math.max(0, Math.round(Number(combat?.damagePerTick) || 0))
  return Array(tickCount).fill(perTick)
}

/**
 * AbilityManager: reads assets/manifests/abilities.json, preloads active tier
 * assets, enforces cooldowns + EscalationGovernor budgets, and plays
 * synchronized [Animation + Effekseer VFX + ShaderVFX + SpriteFX + Hitbox]
 * timelines. Manifest abilities are kept cleanly isolated from ephemeral
 * compiled spells (bounded LRU) so the HUD & caches never grow unboundedly.
 */
export class AbilityManager {
  constructor({
    manifestUrl = '/assets/manifests/abilities.json',
    effekseerBridge,
    shaderRegistry,
    motionController,
    spriteLayer,
    choreographyRenderer = null,
    styleAdapter = null,
    governor,
    onHitTick = null,
    onAbilityTrigger = null,
    onVoxelOp = null,
    maxDynamicAbilities = 16,
    fetchImpl = globalThis.fetch?.bind(globalThis),
  }) {
    this.manifestUrl = manifestUrl
    this.effekseerBridge = effekseerBridge
    this.shaderRegistry = shaderRegistry
    this.motionController = motionController
    this.spriteLayer = spriteLayer
    this.choreographyRenderer = choreographyRenderer
    this.styleAdapter = styleAdapter
    this.governor = governor
    this.onHitTick = onHitTick
    this.onAbilityTrigger = onAbilityTrigger
    this.onVoxelOp = onVoxelOp
    this.maxDynamicAbilities = Math.max(4, maxDynamicAbilities)
    this._fetch = fetchImpl

    this.manifest = null
    this._manifestAbilities = new Map()
    this._dynamicAbilities = new Map() // Bounded LRU for compiled spells
    this._cooldownUntil = new Map()
    this._activeTimelines = []
    this._nowMs = 0
  }

  async loadManifest(overrideManifest = null) {
    let data = overrideManifest
    if (!data) {
      if (typeof this._fetch !== 'function') {
        throw new Error('AbilityManager requires fetchImpl or an overrideManifest')
      }
      const res = await this._fetch(resolveAssetUrl(this.manifestUrl))
      if (!res.ok) {
        throw new Error(`Failed to load AbilityManifest (${res.status}): ${this.manifestUrl}`)
      }
      data = await res.json()
    }

    const check = validateManifest(data)
    if (!check.valid) {
      throw new Error(`Invalid AbilityManifest: ${check.errors.join('; ')}`)
    }

    this.manifest = data
    this._manifestAbilities.clear()
    for (const ability of data.abilities) {
      this._manifestAbilities.set(ability.id, ability)
    }

    await this.preloadAll()
    this._syncSpriteCooldowns()
    return this.manifest
  }

  async preloadAll() {
    const tasks = []
    const loadedAtlases = new Set()

    for (const ab of this._manifestAbilities.values()) {
      if (this.motionController && ab.animation?.clip) {
        tasks.push(this.motionController.preloadClip(ab.id, resolveAssetUrl(ab.animation.clip), ab.durationMs))
      }
      if (this.effekseerBridge && ab.vfx) {
        tasks.push(
          this.effekseerBridge.preloadEffect(ab.id, {
            ...ab.vfx,
            canonicalPath: ab.vfx.path,
            path: resolveAssetUrl(ab.vfx.path),
          }),
        )
      }
      if (this.shaderRegistry && ab.ultimateShader?.enabled) {
        tasks.push(
          this.shaderRegistry.preloadShader(ab.ultimateShader.shaderId, resolveAssetUrl(ab.ultimateShader.shaderPath)),
        )
      }
      if (this.spriteLayer && ab.hud?.iconAtlas && !loadedAtlases.has(ab.hud.iconAtlas)) {
        loadedAtlases.add(ab.hud.iconAtlas)
        tasks.push(
          this.spriteLayer.loadAtlas(ab.hud.iconAtlas, resolveAssetUrl(ab.hud.iconSheet), resolveAssetUrl(ab.hud.iconAtlas)),
        )
      }
      if (this.spriteLayer && ab.hud?.hitSparkAtlas && !loadedAtlases.has(ab.hud.hitSparkAtlas)) {
        loadedAtlases.add(ab.hud.hitSparkAtlas)
        tasks.push(
          this.spriteLayer.loadAtlas(
            ab.hud.hitSparkAtlas,
            resolveAssetUrl(ab.hud.hitSparkSheet),
            resolveAssetUrl(ab.hud.hitSparkAtlas),
          ),
        )
      }
    }

    await Promise.allSettled(tasks)
  }

  listAbilities() {
    return Array.from(this._manifestAbilities.values()).sort((a, b) => a.tier - b.tier)
  }

  getAbility(id) {
    return this._manifestAbilities.get(id) || this._dynamicAbilities.get(id) || null
  }

  get manifestCount() {
    return this._manifestAbilities.size
  }

  get dynamicCacheSize() {
    return this._dynamicAbilities.size
  }

  get cooldownCacheSize() {
    return this._cooldownUntil.size
  }

  getRemainingCooldownMs(abilityId) {
    const until = this._cooldownUntil.get(abilityId) || 0
    return Math.max(0, until - this._nowMs)
  }

  _putDynamicAbility(key, ability) {
    if (this._dynamicAbilities.has(key)) {
      this._dynamicAbilities.delete(key)
    }
    this._dynamicAbilities.set(key, ability)
    while (this._dynamicAbilities.size > this.maxDynamicAbilities) {
      const oldestKey = this._dynamicAbilities.keys().next().value
      this._dynamicAbilities.delete(oldestKey)
      if (!this._manifestAbilities.has(oldestKey)) {
        this._cooldownUntil.delete(oldestKey)
        this.motionController?.evictDynamicClip?.(oldestKey)
      }
    }
  }

  /**
   * Executes a dynamically compiled modular spell (or native Grimoire JSON)
   * directly through the unified AbilityManager pipeline without polluting the
   * manifest registry or HUD cooldown strip.
   */
  triggerCompiledSpell(compiledSpell, opts = {}) {
    if (!compiledSpell || typeof compiledSpell !== 'object') {
      return { ok: false, reason: 'invalid_compiled_spell' }
    }
    const adapted = compiledSpellToAbility(compiledSpell)
    const runtimeKey = adapted.runtimeKey || adapted.id
    this._putDynamicAbility(runtimeKey, adapted)
    return this._executeAbility(adapted, runtimeKey, opts)
  }

  trigger(abilityId, opts = {}) {
    const ability = this.getAbility(abilityId)
    if (!ability) {
      return { ok: false, reason: 'unknown_ability', abilityId }
    }
    return this._executeAbility(ability, abilityId, opts)
  }

  _executeAbility(
    ability,
    runtimeKey,
    { direction = new THREE.Vector3(0, 0, -1), screenOrigin = new THREE.Vector2(0.5, 0.5), bypassCooldown = false } = {},
  ) {
    const remaining = this.getRemainingCooldownMs(runtimeKey)
    if (!bypassCooldown && remaining > 0) {
      return { ok: false, reason: 'on_cooldown', abilityId: ability.id, remainingMs: Math.ceil(remaining) }
    }

    this._cooldownUntil.set(runtimeKey, this._nowMs + ability.cooldownMs)

    // 1. Body motion (.glb clip via AnimationMixer)
    const animResult = this.motionController
      ? this.motionController.play(runtimeKey, {
          blendInMs: ability.animation?.blendInMs ?? 150,
          loop: Boolean(ability.animation?.loop),
          clipUrl: resolveAssetUrl(ability.animation?.clip),
        })
      : null

    // 2. Attach-bone world origin for 3D VFX
    const origin = this.motionController
      ? this.motionController.getBoneWorldPosition(ability.vfx?.attachBone || 'Root')
      : new THREE.Vector3(0, 1, 0)

    // 3. Effekseer 3D VFX (skip generic fallback mesh when dedicated 3D choreography handles visuals)
    const hasChoreography = Boolean(this.choreographyRenderer && ability.compiledSpell?.choreography)
    const maxEmitters = this.governor?.maxConcurrentEmitters ?? 8
    const vfxResult =
      this.effekseerBridge && (!hasChoreography || this.effekseerBridge.mode === 'wasm')
        ? this.effekseerBridge.spawn(
            ability,
            origin,
            direction,
            { maxEmitters, maxParticles: this.effekseerBridge.vramParticleCap },
          )
        : null

    // 4. Heavyweight / Ultimate GLSL shader pass
    const shaderResult = this.shaderRegistry
      ? this.shaderRegistry.trigger(ability, { originUv: screenOrigin, governor: this.governor })
      : null

    // 4b. Multi-stage 3D choreography (when compiled from natural-language prompt)
    const choreoResult =
      this.choreographyRenderer && ability.compiledSpell?.choreography
        ? this.choreographyRenderer.spawn(ability.compiledSpell, origin, direction, { governor: this.governor })
        : null

    // 5. OpenFX 2D hit-spark
    if (this.spriteLayer) {
      this.spriteLayer.spawnHitSpark({
        atlasPath: ability.hud?.hitSparkAtlas,
        sheetPath: ability.hud?.hitSparkSheet,
        frameKey: ability.hud?.hitSparkKey,
        x: screenOrigin.x,
        y: screenOrigin.y,
        color: ability.hud?.accentColor || '#fbbf24',
        scale: 1.0 + ability.tier * 0.25,
      })
    }

    // 6. Voxel / Domain hook for modular compiled spells
    if (ability.compiledSpell?.voxel_op && typeof this.onVoxelOp === 'function') {
      this.onVoxelOp({
        abilityId: ability.id,
        compound: ability.compiledSpell.composition?.compound_state,
        color: ability.hud?.accentColor || '#38bdf8',
        tier: ability.spellTier || ability.tier,
        utilities: ability.compiledSpell.composition?.utilities || [],
        voxelOp: ability.compiledSpell.voxel_op,
        origin: origin.clone(),
        direction: direction.clone().normalize(),
      })
    }

    // 7. Combat hitbox timeline with exact damage schedule
    const durationMs = ability.durationMs || 1200
    const tickIntervalMs = Math.max(50, ability.combat?.tickIntervalMs || 200)
    const tickDamages = buildTickDamageSchedule(ability.combat || {}, durationMs, tickIntervalMs)
    const timeline = {
      abilityId: ability.id,
      name: ability.name,
      tier: ability.tier,
      elapsedMs: 0,
      durationMs,
      tickIntervalMs,
      nextTickMs: 0,
      ticksFired: 0,
      tickDamages,
      combat: ability.combat || {},
      origin: origin.clone(),
      direction: direction.clone().normalize(),
    }
    this._activeTimelines.push(timeline)

    const record = {
      ok: true,
      abilityId: ability.id,
      runtimeKey,
      name: ability.name,
      tier: ability.tier,
      animation: animResult,
      vfxKind: vfxResult?.kind || 'none',
      shaderHalfRes: Boolean(shaderResult?.halfRes),
      choreographyStages: choreoResult?.stages?.length || 0,
    }

    this._syncSpriteCooldowns()
    if (typeof this.onAbilityTrigger === 'function') {
      this.onAbilityTrigger(record)
    }
    return record
  }

  update(deltaSec, camera = null) {
    const dt = Math.min(0.1, Math.max(0, Number(deltaSec) || 0))
    const dtMs = dt * 1000
    this._nowMs += dtMs

    if (this.governor && dtMs > 0) {
      this.governor.recordFrame(dtMs)
      this.effekseerBridge?.enforceCap?.(this.governor.maxConcurrentEmitters)
    }
    this.styleAdapter?.update(dt)
    this.motionController?.update(dt)
    this.effekseerBridge?.update(dt, camera)
    this.choreographyRenderer?.update(dt, this.governor)
    this.shaderRegistry?.update(dt, this.governor)
    this.spriteLayer?.update(dt)

    for (let i = this._activeTimelines.length - 1; i >= 0; i -= 1) {
      const tl = this._activeTimelines[i]
      tl.elapsedMs += dtMs
      while (tl.elapsedMs >= tl.nextTickMs && tl.ticksFired < tl.tickDamages.length) {
        const dmg = tl.tickDamages[tl.ticksFired]
        tl.ticksFired += 1
        tl.nextTickMs += tl.tickIntervalMs
        if (typeof this.onHitTick === 'function') {
          this.onHitTick({
            abilityId: tl.abilityId,
            tier: tl.tier,
            tick: tl.ticksFired,
            hitboxType: tl.combat.hitboxType,
            damage: dmg,
            range: tl.combat.range || 0,
            radius: tl.combat.radius || 0,
          })
        }
      }
      if (tl.elapsedMs >= tl.durationMs && tl.ticksFired >= tl.tickDamages.length) {
        this._activeTimelines.splice(i, 1)
      }
    }

    this._syncSpriteCooldowns()
  }

  _syncSpriteCooldowns() {
    if (!this.spriteLayer) return
    // Sync ONLY manifest abilities so ephemeral compiled spells never crowd the HUD
    for (const ab of this._manifestAbilities.values()) {
      this.spriteLayer.setCooldownState(ab.id, {
        remainingMs: this.getRemainingCooldownMs(ab.id),
        totalMs: ab.cooldownMs,
        iconAtlas: ab.hud?.iconAtlas,
        iconSheet: ab.hud?.iconSheet,
        iconKey: ab.hud?.iconKey,
        color: ab.hud?.accentColor || '#38bdf8',
        tier: ab.tier,
      })
    }
  }

  get activeTimelineCount() {
    return this._activeTimelines.length
  }
}
