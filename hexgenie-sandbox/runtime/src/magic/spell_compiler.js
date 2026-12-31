/**
 * HexGenieOS Unrestricted Modular Spell Compiler + Rhythm Cast Buffer
 * Implements the 7-axis modular spell algebra, named & procedural compound
 * blending, mastery tracking, rhythm-gated inter-sign casting, and an adapter
 * that compiles any modular spell into an AbilityManager-executable entry.
 */

export const ELEMENT_COLORS = Object.freeze({
  FIRE: [255, 85, 0],
  WATER: [30, 144, 255],
  ICE: [140, 235, 255],
  EARTH: [139, 98, 60],
  WIND: [195, 255, 220],
  LIGHTNING: [175, 110, 255],
  FORCE: [255, 255, 255],
})

export const ELEMENT_STATUS = Object.freeze({
  FIRE: 'BURN',
  WATER: 'SOAK',
  ICE: 'CHILL_FREEZE',
  EARTH: 'STAGGER',
  WIND: 'LAUNCH',
  LIGHTNING: 'SHOCK_STUN',
  FORCE: 'KNOCKBACK',
})

export const FORM_TOKENS = Object.freeze(['BOLT', 'SPHERE', 'BLOCK', 'BEAM', 'WAVE', 'ZONE', 'COAT', 'SUMMON'])

export const TIER_MAP = Object.freeze({
  T1_SNAP: 1,
  T2_PIERCE: 2,
  T3_CHAIN: 3,
  T4_BURST: 4,
  T5_DOMAIN: 5,
  T5_SUSTAINED: 5,
})

export const UTILITY_TOKENS = Object.freeze([
  'PROTECT_SHIELD',
  'PROTECT_WALL',
  'PROTECT_DOME',
  'PROTECT_ARMOR',
  'PROTECT_REFLECT',
  'MOVE_DASH',
  'MOVE_BLINK',
  'MOVE_LAUNCH',
  'MOVE_GLIDE',
  'MOVE_TETHER',
  'ILLUSION_CLONE',
  'ILLUSION_CLOAK',
  'ILLUSION_FLASH',
  'ILLUSION_DOMAIN',
  'ILLUSION_MIMIC',
])

export const NAMED_COMPOUNDS = Object.freeze({
  'EARTH+FIRE': { name: 'LAVA', colorHex: '#FF3B00', bonusStatus: 'MOLTEN_DOT' },
  'ICE+WIND': { name: 'COLD_AIR', colorHex: '#AEEFFF', bonusStatus: 'FROSTBITE_SLOW' },
  'FIRE+WIND': { name: 'HOT_AIR', colorHex: '#FF9A3C', bonusStatus: 'HEAT_PUSH' },
  'LIGHTNING+WIND': { name: 'ELECTRIC_AIR', colorHex: '#C28FFF', bonusStatus: 'STATIC_FIELD' },
  'FIRE+ICE': { name: 'THERMAL_STEAM', colorHex: '#DCE8F2', bonusStatus: 'BLIND_SCALD' },
  'LIGHTNING+WATER': { name: 'CONDUCTIVE_SURGE', colorHex: '#6EC6FF', bonusStatus: 'CHAIN_AMPLIFY' },
  'EARTH+ICE': { name: 'PERMAFROST', colorHex: '#7DA8B8', bonusStatus: 'ROOT_SHATTER' },
  'FIRE+LIGHTNING': { name: 'PLASMA', colorHex: '#FF4FD8', bonusStatus: 'ARMOR_MELT' },
})

const FORM_SET = new Set(FORM_TOKENS)
const UTILITY_SET = new Set(UTILITY_TOKENS)

export function isElementToken(token) {
  return typeof token === 'string' && Object.prototype.hasOwnProperty.call(ELEMENT_COLORS, token)
}

export function isFormToken(token) {
  return typeof token === 'string' && FORM_SET.has(token)
}

export function isTierToken(token) {
  return typeof token === 'string' && Object.prototype.hasOwnProperty.call(TIER_MAP, token)
}

export function isUtilityToken(token) {
  return typeof token === 'string' && UTILITY_SET.has(token)
}

export function isValidSpellToken(token) {
  return isElementToken(token) || isFormToken(token) || isTierToken(token) || isUtilityToken(token)
}

function rgbToHex(r, g, b) {
  const clamp = n => Math.max(0, Math.min(255, Math.round(n)))
  return (
    '#' +
    [clamp(r), clamp(g), clamp(b)]
      .map(v => v.toString(16).padStart(2, '0'))
      .join('')
      .toUpperCase()
  )
}

function fnv1aHex(str) {
  let hash = 0x811c9dc5
  for (let i = 0; i < str.length; i += 1) {
    hash ^= str.charCodeAt(i)
    hash = Math.imul(hash, 0x01000193)
  }
  return (hash >>> 0).toString(16).padStart(8, '0')
}

export function blendElementColors(elements) {
  if (!Array.isArray(elements) || elements.length === 0) return '#FFFFFF'
  const sum = elements.reduce(
    (acc, el) => {
      const rgb = ELEMENT_COLORS[el] || [255, 255, 255]
      return [acc[0] + rgb[0], acc[1] + rgb[1], acc[2] + rgb[2]]
    },
    [0, 0, 0],
  )
  return rgbToHex(sum[0] / elements.length, sum[1] / elements.length, sum[2] / elements.length)
}

/**
 * Tracks per-signature spell mastery progression:
 *   0 = Unlearned (0 casts)
 *   1 = Novice (1-4 casts)
 *   2 = Adept (5-14 casts)
 *   3 = Mastered (15+ casts)
 */
export class SpellMasteryTracker {
  constructor() {
    this._castCounts = new Map()
  }

  recordSuccess(signature) {
    const next = (this._castCounts.get(signature) ?? 0) + 1
    this._castCounts.set(signature, next)
    return this.getMasteryLevel(signature)
  }

  getMasteryLevel(signature) {
    const count = this._castCounts.get(signature) ?? 0
    if (count >= 15) return 3
    if (count >= 5) return 2
    if (count >= 1) return 1
    return 0
  }

  getCastCount(signature) {
    return this._castCounts.get(signature) ?? 0
  }

  snapshot() {
    const entries = {}
    for (const [sig, count] of this._castCounts.entries()) {
      entries[sig] = { count, level: this.getMasteryLevel(sig) }
    }
    return entries
  }
}

/**
 * Maps modular Spell IR tokens onto one of the 5 core StyleVFXAdapter primitives
 * (sphere, bolt, beam, block, impact) and derives style-invariant structural &
 * kinetic profiles.
 */
export function inferSpellStructure({ elements = ['FORCE'], forms = ['BOLT'], utilities = [], tier = 1 } = {}) {
  const primaryForm = forms[0] || 'BOLT'
  const isProtect =
    primaryForm === 'BLOCK' ||
    utilities.some(u => u.startsWith('PROTECT_'))
  const isFireLike = elements.includes('FIRE')
  const isFluidElement = elements.some(e => e === 'FIRE' || e === 'WATER' || e === 'WIND' || e === 'LIGHTNING')

  let vfxPrimitive = 'bolt'
  if (primaryForm === 'SPHERE') vfxPrimitive = 'sphere'
  else if (primaryForm === 'BEAM') vfxPrimitive = 'beam'
  else if (primaryForm === 'BLOCK' || isProtect) vfxPrimitive = 'block'
  else if (primaryForm === 'ZONE' || primaryForm === 'WAVE') vfxPrimitive = 'impact'
  else vfxPrimitive = 'bolt'

  if (isProtect || (primaryForm === 'BLOCK' && elements.includes('EARTH'))) {
    return {
      vfxPrimitive,
      structuralClass: 'manufactured_rigid',
      structuralProfile: {
        rigTemplate: utilities.includes('PROTECT_SHIELD') ? 'manufactured_shield_v1' : 'procedural_block',
        silhouetteLock: 0.88,
        seamHardness: 0.9,
        allowStyleSteppedFPS: false,
      },
      kineticProfile: {
        idle: { type: 'micro_hover_stabilized', amplitude: 0.01 },
      },
      styleOverrides: {
        stepped_clay: { maxWobbleDisplacement: 0.004 },
        braided_cord: { stitchGaugeMultiplier: 2.2 },
      },
    }
  }

  if (isFluidElement) {
    return {
      vfxPrimitive,
      structuralClass: 'elemental_fluid',
      structuralProfile: {
        rigTemplate: isFireLike && (vfxPrimitive === 'sphere' || vfxPrimitive === 'beam' || primaryForm === 'COAT')
          ? 'procedural_flame_cone'
          : `procedural_${vfxPrimitive}`,
        silhouetteLock: isFireLike ? 0.15 : 0.22,
        seamHardness: 0.0,
        allowStyleSteppedFPS: true,
      },
      kineticProfile: {
        active: {
          advectionSpeed: isFireLike ? 3.8 : 2.6,
          curlNoiseFrequency: isFireLike ? 2.4 : 1.8,
          flickerFrequencies: [11.0, 17.3],
          tipPinchOff: isFireLike,
        },
      },
      styleOverrides: {},
    }
  }

  return {
    vfxPrimitive,
    structuralClass: 'arcane_construct',
    structuralProfile: {
      rigTemplate: `procedural_${vfxPrimitive}`,
      silhouetteLock: 0.65,
      seamHardness: 0.6,
      allowStyleSteppedFPS: tier <= 2,
    },
    kineticProfile: {
      active: {
        advectionSpeed: 1.6,
        curlNoiseFrequency: 1.4,
        flickerFrequencies: [9.0, 14.7],
        tipPinchOff: false,
      },
    },
    styleOverrides: {},
  }
}

/**
 * Compiles any valid combination of modular spell tokens into a deterministic
 * CompiledSpell payload ready for the Three.js r187 runtime.
 */
export function compileSpell(tokens, rhythmBonusMultiplier = 1.0, totalCastTimeMs = 0, vramParticleCap = 400) {
  if (!Array.isArray(tokens) || tokens.length === 0) {
    throw new Error('compileSpell requires a non-empty array of SpellTokens')
  }
  const normalized = tokens.map(t => String(t).trim().toUpperCase())
  for (const t of normalized) {
    if (!isValidSpellToken(t)) {
      throw new Error(`Invalid spell token: ${t}`)
    }
  }

  const uniqueElements = Array.from(new Set(normalized.filter(isElementToken)))
  const forms = Array.from(new Set(normalized.filter(isFormToken)))
  const tiers = normalized.filter(isTierToken).map(t => TIER_MAP[t])
  const utilities = Array.from(new Set(normalized.filter(isUtilityToken)))

  const activeElements = uniqueElements.length > 0 ? uniqueElements : ['FORCE']
  const activeForms = forms.length > 0 ? forms : ['BOLT']
  const tier = tiers.length > 0 ? Math.max(...tiers) : 1

  const sortedElKey = [...activeElements].sort().join('+')
  const named = NAMED_COMPOUNDS[sortedElKey]
  const compoundState = named
    ? named.name
    : activeElements.length > 1
      ? `HYBRID_${sortedElKey.replace(/\+/g, '_')}`
      : activeElements[0]

  const primaryColor = named ? named.colorHex : blendElementColors(activeElements)
  const secondaryColor =
    activeElements.length > 1
      ? rgbToHex(...ELEMENT_COLORS[activeElements[activeElements.length - 1]])
      : '#FFF6CC'

  const statusEffects = activeElements.map(e => ELEMENT_STATUS[e])
  if (named) statusEffects.push(named.bonusStatus)

  const complexityBonus = 1 + (normalized.length - 2) * 0.12
  const clampedRhythm = Math.max(1.0, Math.min(1.25, Number(rhythmBonusMultiplier) || 1.0))
  const baseDamage = Math.round(18 * (1 + (tier - 1) * 0.45) * Math.max(1, complexityBonus) * clampedRhythm)
  const pierceCount = tier === 2 ? 4 : tier === 5 ? 99 : activeForms.includes('BEAM') ? 10 : 1
  const chainTargets = tier === 3 ? 4 + (activeElements.includes('LIGHTNING') ? 2 : 0) : 0
  const aoeRadius =
    tier >= 4 || activeForms.includes('ZONE') || activeForms.includes('SPHERE')
      ? Math.min(6.0, 1.5 + tier * 0.65)
      : 0.5

  let voxelAction = 'NONE'
  if (activeForms.includes('BLOCK') || utilities.includes('PROTECT_WALL')) {
    voxelAction = 'PLACE_BLOCK'
  } else if (activeForms.includes('BEAM') && tier >= 4) {
    voxelAction = 'CARVE_CYLINDER'
  } else if (activeElements.includes('FIRE') && activeElements.includes('EARTH')) {
    voxelAction = 'MELT'
  } else if (activeElements.includes('ICE') && tier >= 3) {
    voxelAction = 'FREEZE'
  } else if (tier >= 4) {
    voxelAction = 'CARVE_SPHERE'
  }

  const safeCap = Math.max(20, Math.min(400, Number(vramParticleCap) || 400))
  const rawParticles = 60 + normalized.length * 45 + tier * 35
  const maxParticles = Math.min(safeCap, rawParticles)

  const signature = normalized.join('>')
  const sigHash = fnv1aHex(signature)
  const prefix = `custom_${compoundState.toLowerCase()}_${activeForms[0].toLowerCase()}`
    .replace(/[^a-z0-9_]/g, '_')
    .slice(0, 50)
  const safeId = `${prefix}_t${tier}_${sigHash}`.slice(0, 64)
  const inferred = inferSpellStructure({
    elements: activeElements,
    forms: activeForms,
    utilities,
    tier,
  })

  return {
    spell_id: safeId,
    signature,
    grammar_tokens: [...normalized],
    vfxPrimitive: inferred.vfxPrimitive,
    structuralClass: inferred.structuralClass,
    structuralProfile: inferred.structuralProfile,
    kineticProfile: inferred.kineticProfile,
    styleOverrides: inferred.styleOverrides,
    composition: {
      elements: activeElements,
      compound_state: compoundState,
      forms: activeForms,
      utilities,
      tier,
    },
    mechanics: {
      base_damage: baseDamage,
      pierce_count: pierceCount,
      chain_targets: chainTargets,
      aoe_radius_voxels: Number(aoeRadius.toFixed(2)),
      knockback_impulse: activeElements.includes('WIND') || activeElements.includes('FORCE') ? 14 : 6,
      status_effects: Array.from(new Set(statusEffects)),
      rhythm_bonus_multiplier: Number(clampedRhythm.toFixed(2)),
      total_cast_time_ms: Math.max(0, Math.round(totalCastTimeMs)),
      cooldown_sec: Number((1.0 + tier * 1.1 + normalized.length * 0.35).toFixed(2)),
    },
    vfx_threejs: {
      shader_preset: `${activeForms[0].toLowerCase()}_${compoundState.toLowerCase()}`,
      primary_color: primaryColor,
      secondary_color: secondaryColor,
      max_particles: maxParticles,
      point_light_intensity: Math.min(4.5, 1.2 + tier * 0.5),
    },
    voxel_op: {
      action: voxelAction,
      radius: Number(Math.min(3.5, 0.75 + tier * 0.45).toFixed(2)),
      max_range: activeForms.includes('BEAM') ? 24 : 14,
    },
  }
}

export const DEFAULT_RHYTHM_CONFIG = Object.freeze({
  baseMaxInterSignMs: 700,
  minInterSignMs: 420,
  tightenPerTokenMs: 35,
  targetBeatMs: 450,
  voiceLatencyOffsetMs: 220,
  minConfidence: 0.75,
})

/**
 * Rhythm-gated spell sign buffer: enforces inter-sign deadlines, tightens
 * tempo as chains lengthen, compensates for faster-whisper voice latency,
 * scores cadence consistency, and updates SpellMasteryTracker on release.
 */
export class RhythmCastBuffer {
  constructor(mastery = new SpellMasteryTracker(), config = {}) {
    this.mastery = mastery
    this.config = { ...DEFAULT_RHYTHM_CONFIG, ...config }
    this._sequence = []
    this._timestamps = []
    this._beatDeltas = []
  }

  get sequence() {
    return [...this._sequence]
  }

  getCurrentWindowMs() {
    const tightened = this.config.baseMaxInterSignMs - this._sequence.length * this.config.tightenPerTokenMs
    return Math.max(this.config.minInterSignMs, tightened)
  }

  pushToken(event) {
    if (!event || typeof event !== 'object') return null
    if ((event.confidence ?? 0) < this.config.minConfidence) return null
    const token = String(event.token || '').trim().toUpperCase()
    if (!isValidSpellToken(token)) {
      throw new Error(`Unknown SpellToken in RhythmCastBuffer: ${event.token}`)
    }

    const effectiveTime =
      event.source === 'VOICE'
        ? Math.max(0, event.timestampMs - this.config.voiceLatencyOffsetMs)
        : event.timestampMs

    if (this._timestamps.length > 0) {
      const lastTime = this._timestamps[this._timestamps.length - 1]
      const elapsed = effectiveTime - lastTime
      const allowed = this.getCurrentWindowMs()

      if (elapsed < 0) {
        const failedSequence = [...this._sequence]
        this.reset()
        return { status: 'FIZZLE_TOO_SLOW', elapsedMs: elapsed, allowedMs: allowed, failedSequence }
      }

      // Debounce repeated same-token detections within 120ms
      if (token === this._sequence[this._sequence.length - 1] && elapsed < 120) {
        return null
      }

      if (elapsed > allowed) {
        const failedSequence = [...this._sequence]
        this.reset()
        return { status: 'FIZZLE_TOO_SLOW', elapsedMs: elapsed, allowedMs: allowed, failedSequence }
      }

      this._beatDeltas.push(Math.max(0, elapsed))
    }

    this._sequence.push(token)
    this._timestamps.push(effectiveTime)

    const nextAllowed = this.getCurrentWindowMs()
    const beatScore = this._computeBeatConsistency()

    return {
      status: 'TOKEN_ACCEPTED',
      sequence: [...this._sequence],
      deadlineMs: effectiveTime + nextAllowed,
      beatScore,
    }
  }

  tick(nowMs) {
    if (this._timestamps.length === 0) return null
    const elapsed = nowMs - this._timestamps[this._timestamps.length - 1]
    const allowed = this.getCurrentWindowMs()

    if (elapsed > allowed) {
      const failedSequence = [...this._sequence]
      this.reset()
      return { status: 'FIZZLE_TOO_SLOW', elapsedMs: elapsed, allowedMs: allowed, failedSequence }
    }
    return null
  }

  releaseCast(nowMs, { vramParticleCap = 400 } = {}) {
    if (this._sequence.length === 0) return null

    const elapsed = nowMs - this._timestamps[this._timestamps.length - 1]
    const allowed = this.getCurrentWindowMs()
    if (elapsed > allowed) {
      const failedSequence = [...this._sequence]
      this.reset()
      return { status: 'FIZZLE_TOO_SLOW', elapsedMs: elapsed, allowedMs: allowed, failedSequence }
    }

    const totalCastTimeMs = Math.max(0, nowMs - this._timestamps[0])
    const rhythmBonus = 1.0 + this._computeBeatConsistency() * 0.25
    const spell = compileSpell(this._sequence, rhythmBonus, totalCastTimeMs, vramParticleCap)
    const masteryLevel = this.mastery.recordSuccess(spell.signature)

    this.reset()
    return { status: 'CAST_READY', spell, masteryLevel }
  }

  _computeBeatConsistency() {
    if (this._beatDeltas.length === 0) return 0.5
    const avgError =
      this._beatDeltas.reduce((acc, d) => acc + Math.abs(d - this.config.targetBeatMs), 0) / this._beatDeltas.length
    return Math.max(0, Math.min(1, 1 - avgError / this.config.targetBeatMs))
  }

  reset() {
    this._sequence = []
    this._timestamps = []
    this._beatDeltas = []
  }
}

/**
 * Adapts a CompiledSpell (or native Grimoire spell JSON) into an AbilityManifest
 * runtime entry so it executes seamlessly through AbilityManager, MotionController,
 * EffekseerBridge, ShaderVFXRegistry, SpriteFXLayer, and EscalationGovernor.
 */
export function compiledSpellToAbility(spell) {
  const tier = Math.max(1, Math.min(5, Number(spell?.composition?.tier) || 1))
  const forms = Array.isArray(spell?.composition?.forms)
    ? spell.composition.forms
    : [spell?.composition?.form || 'BOLT']
  const primaryForm = forms[0] || 'BOLT'
  const color = spell?.vfx_threejs?.primary_color || '#38BDF8'

  // Map 5 spell tiers cleanly onto our 4 baked starter asset tracks
  const assetTier = Math.min(4, tier)
  const animMap = {
    1: '/assets/animations/street_shockwave_slam.glb',
    2: '/assets/animations/elemental_fireball.glb',
    3: '/assets/animations/cosmic_flight_dash.glb',
    4: '/assets/animations/titan_beam_charge.glb',
  }
  const shaderMap = {
    1: { id: 'vfx_forge_shockwave_ring', path: '/assets/shaders/vfx_forge_shockwave_ring.glsl' },
    2: { id: 'vfx_forge_fireball_plasma', path: '/assets/shaders/vfx_forge_fireball_plasma.glsl' },
    3: { id: 'vfx_forge_cosmic_nova', path: '/assets/shaders/vfx_forge_cosmic_nova.glsl' },
    4: { id: 'vfx_forge_heat_distortion', path: '/assets/shaders/vfx_forge_heat_distortion.glsl' },
  }
  const sparkMap = {
    1: 'impact_street_01',
    2: 'impact_fire_01',
    3: 'impact_cosmic_01',
    4: 'impact_kaiju_01',
  }
  const iconMap = {
    1: 'shockwave_slam_01',
    2: 'elemental_fireball_01',
    3: 'cosmic_dash_01',
    4: 'atomic_beam_01',
  }

  let fallbackKind = 'projectile_orb'
  let attachBone = 'RightHand'
  let hitboxType = 'projectile_sphere'
  if (primaryForm === 'BEAM' || tier >= 5) {
    fallbackKind = 'atomic_beam'
    attachBone = 'Head'
    hitboxType = 'sweeping_cylinder'
  } else if (primaryForm === 'WAVE' || primaryForm === 'COAT') {
    fallbackKind = 'cosmic_streak'
    attachBone = 'Spine'
    hitboxType = 'sweeping_capsule'
  } else if (primaryForm === 'ZONE' || primaryForm === 'BLOCK' || tier === 1) {
    fallbackKind = 'shockwave_ring'
    attachBone = 'Root'
    hitboxType = 'ground_sphere'
  }

  const choreo = spell?.choreography || null
  const shaderSpec = choreo?.shaderId && choreo?.shaderPath
    ? { id: choreo.shaderId, path: choreo.shaderPath }
    : shaderMap[assetTier]
  const cooldownMs = Math.max(250, Math.round((spell?.mechanics?.cooldown_sec ?? 2.0) * 1000))
  const durationMs = choreo?.durationMs
    ? Math.min(6000, Math.max(1200, Math.round(choreo.durationMs)))
    : Math.min(3500, Math.max(700, 700 + tier * 420))
  const tickIntervalMs = Math.max(100, 240 - tier * 25)
  const tickCount = Math.max(1, Math.floor(durationMs / tickIntervalMs) + 1)

  let totalDamage = 0
  if (Number.isFinite(spell?.mechanics?.damage_per_sec)) {
    totalDamage = Math.max(0, Math.round(spell.mechanics.damage_per_sec * (durationMs / 1000)))
  } else if (Number.isFinite(spell?.mechanics?.base_damage)) {
    totalDamage = Math.max(0, Math.round(spell.mechanics.base_damage))
  }
  const damagePerTick = totalDamage === 0 ? 0 : Math.round(totalDamage / tickCount)
  const runtimeKey = spell.signature || (Array.isArray(spell.grammar_tokens) && spell.grammar_tokens.length > 0
    ? `${spell.spell_id}:${spell.grammar_tokens.join('>')}`
    : spell.spell_id)
  const inferred = spell.structuralProfile
    ? {
        vfxPrimitive: spell.vfxPrimitive || (primaryForm === 'BEAM' ? 'beam' : primaryForm === 'BLOCK' ? 'block' : primaryForm === 'SPHERE' ? 'sphere' : primaryForm === 'ZONE' || primaryForm === 'WAVE' ? 'impact' : 'bolt'),
        structuralClass: spell.structuralClass || 'arcane_construct',
        structuralProfile: spell.structuralProfile,
        kineticProfile: spell.kineticProfile || {},
        styleOverrides: spell.styleOverrides || {},
      }
    : inferSpellStructure({
        elements: spell?.composition?.elements || ['FORCE'],
        forms,
        utilities: spell?.composition?.utilities || [],
        tier,
      })

  return {
    id: spell.spell_id,
    runtimeKey,
    name: spell.display_name || `${spell.composition?.compound_state || 'CUSTOM'} ${primaryForm} (T${tier})`,
    tier: assetTier,
    spellTier: tier,
    hotkey: '',
    gesture: spell.signature || (spell.grammar_tokens || []).join('_'),
    cooldownMs,
    durationMs,
    vfxPrimitive: inferred.vfxPrimitive,
    structuralClass: inferred.structuralClass,
    structuralProfile: inferred.structuralProfile,
    kineticProfile: inferred.kineticProfile,
    styleOverrides: inferred.styleOverrides,
    animation: {
      clip: animMap[assetTier],
      blendInMs: 110,
      loop: false,
    },
    vfx: {
      type: 'effekseer',
      path: `/assets/vfx/${assetTier === 4 ? 'kaiju_atomic_beam' : assetTier === 3 ? 'cosmic_flight_dash' : assetTier === 2 ? 'elemental_fireball' : 'street_shockwave_slam'}.efkefc`,
      canonicalPath: `/assets/vfx/${assetTier === 4 ? 'kaiju_atomic_beam' : assetTier === 3 ? 'cosmic_flight_dash' : assetTier === 2 ? 'elemental_fireball' : 'street_shockwave_slam'}.efkefc`,
      scale: Number((0.9 + tier * 0.35).toFixed(2)),
      attachBone,
      fallbackColor: color,
      fallbackKind,
    },
    ultimateShader: {
      enabled: true,
      shaderId: shaderSpec.id,
      shaderPath: shaderSpec.path,
      halfRes: tier >= 3,
      intensity: Number((0.8 + tier * 0.18).toFixed(2)),
    },
    hud: {
      iconSheet: '/assets/sprites/ability_icons.png',
      iconAtlas: '/assets/sprites/ability_icons.json',
      iconKey: iconMap[assetTier],
      hitSparkSheet: '/assets/sprites/hit_sparks.png',
      hitSparkAtlas: '/assets/sprites/hit_sparks.json',
      hitSparkKey: sparkMap[assetTier],
      accentColor: color,
    },
    combat: {
      hitboxType,
      range: spell?.voxel_op?.max_range || 14 + tier * 8,
      radius: spell?.mechanics?.aoe_radius_voxels || 2.0,
      totalDamage,
      damagePerTick,
      tickIntervalMs,
    },
    compiledSpell: spell,
  }
}
