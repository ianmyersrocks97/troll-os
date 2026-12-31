import { compileSpell } from './spell_compiler.js'

/**
 * Generic Natural-Language Multi-Stage Power Compiler for HexGenieOS.
 * Takes ANY spoken/typed power description (including ASR homophones like
 * "pedals" -> "petals"), parses temporal stage clauses, infers 7-axis spell
 * tokens, palette, particle/construct geometry primitives, spatial motion, and
 * emits a fully data-driven CompiledSpell + choreography timeline.
 */

const CONNECTOR_RE =
  /\b(?:and\s+then|that\s+then|which\s+then|before\s+turning\s+into|and\s+turn(?:s)?\s+into|that\s+turn(?:s)?\s+into|turn(?:s)?\s+into|becomes?|transform(?:s)?\s+into|shatter(?:s)?\s+into|scatter(?:s)?\s+into|followed\s+by|then)\b/i

const PALETTE_RULES = Object.freeze([
  {
    name: 'blossom',
    words: ['cherry blossom', 'cherry blossoms', 'cherry', 'blossom', 'blossoms', 'sakura', 'rose', 'roses', 'pink', 'petal', 'petals', 'pedal', 'pedals'],
    primary: '#FF7EB6',
    secondary: '#FFD6EA',
    emissive: '#FF3E9D',
    metal: '#E8EEF5',
    edge: '#FFC4E1',
    defaultElement: 'WIND',
  },
  {
    name: 'inferno',
    words: ['fire', 'fires', 'fireball', 'fireballs', 'flame', 'flames', 'flaming', 'blazing', 'lava', 'magma', 'solar', 'ember', 'embers', 'inferno', 'crimson', 'burn', 'burning', 'meteor', 'meteors'],
    primary: '#FF5500',
    secondary: '#FFD166',
    emissive: '#FF2A00',
    metal: '#3B2F2F',
    edge: '#FF8C42',
    defaultElement: 'FIRE',
  },
  {
    name: 'glacial',
    words: ['ice', 'icy', 'frost', 'glacier', 'glaciers', 'blizzard', 'snow', 'freeze', 'freezing', 'crystal', 'crystals', 'icicle', 'icicles'],
    primary: '#7DD3FC',
    secondary: '#E0F2FE',
    emissive: '#38BDF8',
    metal: '#CFE8FF',
    edge: '#FFFFFF',
    defaultElement: 'ICE',
  },
  {
    name: 'voltaic',
    words: ['lightning', 'thunder', 'thunderbolt', 'thunderbolts', 'volt', 'volts', 'plasma', 'shock', 'electric', 'sparks', 'spark'],
    primary: '#A855F7',
    secondary: '#E9D5FF',
    emissive: '#C084FC',
    metal: '#CBD5E1',
    edge: '#D8B4FE',
    defaultElement: 'LIGHTNING',
  },
  {
    name: 'tectonic',
    words: ['earth', 'stone', 'stones', 'rock', 'rocks', 'boulder', 'boulders', 'obsidian', 'metal', 'iron', 'granite', 'tectonic'],
    primary: '#B4784B',
    secondary: '#E6CCB2',
    emissive: '#D97706',
    metal: '#57534E',
    edge: '#F59E0B',
    defaultElement: 'EARTH',
  },
  {
    name: 'tidal',
    words: ['water', 'waters', 'ocean', 'wave', 'waves', 'tidal', 'aqua', 'rain', 'tsunami'],
    primary: '#1E90FF',
    secondary: '#BAE6FD',
    emissive: '#0284C7',
    metal: '#94A3B8',
    edge: '#7DD3FC',
    defaultElement: 'WATER',
  },
  {
    name: 'eclipse',
    words: ['shadow', 'shadows', 'void', 'dark', 'darkness', 'eclipse', 'phantom', 'black hole', 'gravity', 'singularity'],
    primary: '#9333EA',
    secondary: '#F0ABFC',
    emissive: '#7E22CE',
    metal: '#1E1B4B',
    edge: '#E879F9',
    defaultElement: 'FORCE',
  },
])

const WORD_REGEX_CACHE = new Map()

function hasAny(text, words) {
  for (const w of words) {
    let re = WORD_REGEX_CACHE.get(w)
    if (!re) {
      const escaped = w.replace(/[.*+?^${}()|[\]\\]/g, '\\$&').replace(/\s+/g, '\\s+')
      re = new RegExp(`\\b${escaped}\\b`, 'i')
      WORD_REGEX_CACHE.set(w, re)
    }
    if (re.test(text)) return true
  }
  return false
}

function fnv1aHex(str) {
  let hash = 0x811c9dc5
  for (let i = 0; i < str.length; i += 1) {
    hash ^= str.charCodeAt(i)
    hash = Math.imul(hash, 0x01000193)
  }
  return (hash >>> 0).toString(16).padStart(8, '0')
}

const FIREARM_WORDS = Object.freeze([
  'gun', 'guns', 'rifle', 'rifles', 'carbine', 'carbines',
  'minigun', 'miniguns', 'rotary', 'gatling',
  'pistol', 'pistols', 'revolver', 'revolvers',
  'shotgun', 'shotguns', 'firearm', 'firearms', 'smg', 'blaster',
])

const ROTARY_WORDS = Object.freeze(['minigun', 'miniguns', 'rotary', 'gatling'])
const PISTOL_WORDS = Object.freeze(['pistol', 'pistols', 'revolver', 'revolvers'])

const FLAME_WORDS = Object.freeze([
  'fire', 'fires', 'fireball', 'fireballs', 'flame', 'flames', 'flaming', 'blazing', 'inferno', 'ember', 'embers', 'flamethrower',
])

const COLOR_MODIFIERS = Object.freeze([
  { words: ['blue', 'azure', 'cobalt', 'sapphire', 'cyan'], primary: '#38BDF8', secondary: '#E0F2FE', emissive: '#0284C7', edge: '#BAE6FD' },
  { words: ['green', 'emerald', 'fel', 'acid', 'jade'], primary: '#22C55E', secondary: '#DCFCE7', emissive: '#16A34A', edge: '#86EFAC' },
  { words: ['purple', 'violet', 'amethyst', 'magenta'], primary: '#A855F7', secondary: '#F3E8FF', emissive: '#9333EA', edge: '#D8B4FE' },
  { words: ['gold', 'golden', 'yellow', 'sun'], primary: '#FACC15', secondary: '#FEF9C3', emissive: '#EAB308', edge: '#FDE047' },
  { words: ['white', 'silver', 'holy', 'pure'], primary: '#E2E8F0', secondary: '#FFFFFF', emissive: '#CBD5E1', edge: '#FFFFFF' },
])

function inferColorOverride(lower) {
  for (const mod of COLOR_MODIFIERS) {
    if (hasAny(lower, mod.words)) return mod
  }
  return null
}

function inferPalette(lower) {
  const colorOverride = inferColorOverride(lower)
  for (const rule of PALETTE_RULES) {
    if (hasAny(lower, rule.words)) {
      if (colorOverride) {
        return {
          ...rule,
          primary: colorOverride.primary,
          secondary: colorOverride.secondary,
          emissive: colorOverride.emissive,
          edge: colorOverride.edge,
        }
      }
      return rule
    }
  }
  return {
    name: 'arcane',
    primary: colorOverride?.primary || '#38BDF8',
    secondary: colorOverride?.secondary || '#E0F2FE',
    emissive: colorOverride?.emissive || '#0EA5E9',
    metal: '#E2E8F0',
    edge: colorOverride?.edge || '#7DD3FC',
    defaultElement: 'FORCE',
  }
}

function inferParticleShape(lower) {
  if (hasAny(lower, ['petal', 'petals', 'pedal', 'pedals', 'blossom', 'blossoms', 'leaf', 'leaves', 'feather', 'feathers'])) return 'petal'
  if (hasAny(lower, ['shard', 'shards', 'crystal', 'crystals', 'ice', 'icicle', 'icicles', 'blade', 'blades', 'razor', 'needle', 'needles', 'thorn', 'thorns'])) return 'shard'
  return 'orb'
}

function inferConstructShape(lower) {
  if (hasAny(lower, ['katana', 'katanas', 'sword', 'swords', 'blade', 'blades', 'scimitar', 'dagger', 'daggers'])) return 'blade'
  if (hasAny(lower, ['spear', 'spears', 'lance', 'lances', 'javelin', 'javelins', 'spike', 'spikes', 'icicle', 'icicles'])) return 'spear'
  return 'pillar'
}

function splitPromptIntoClauses(prompt) {
  const normalized = prompt
    .replace(/\r?\n/g, ' ')
    .replace(/\s+/g, ' ')
    .trim()
  if (!normalized) return []

  const pieces = normalized
    .split(/(?:[.;]\s+)|(?:\b(?:and\s+then|that\s+then|which\s+then|followed\s+by)\b)/i)
    .flatMap(segment => segment.split(CONNECTOR_RE))
    .map(s => s.replace(/^[,.\s;]+|[,.\s;]+$/g, ''))
    .filter(s => s.length >= 4 && !/^(?:that|which|then|and|it|they|a|an|the)$/i.test(s))

  return pieces.slice(0, 5)
}

function classifyClause(clause, index, globalLower) {
  const c = clause.toLowerCase()
  const hasBeam = hasAny(c, ['beam', 'beams', 'laser', 'lasers', 'ray', 'rays', 'torrent', 'breath', 'cannon'])
  const hasFirearm = hasAny(c, FIREARM_WORDS)
  const hasFlame = hasAny(c, FLAME_WORDS)
  const hasConstruct = hasAny(c, [
    'katana', 'katanas', 'blade', 'blades', 'sword', 'swords',
    'spear', 'spears', 'lance', 'lances',
    'pillar', 'pillars', 'monolith', 'monoliths', 'wall', 'walls', 'spire', 'spires', 'shield', 'dome', 'barrier',
  ])
  const hasSwarm = hasAny(c, [
    'petal', 'petals', 'pedal', 'pedals', 'blossom', 'blossoms',
    'swarm', 'millions', 'thousands', 'storm', 'blizzard', 'barrage',
    'shards', 'embers', 'sparks', 'leaves', 'needles', 'crystals', 'flames', 'boulders', 'rocks',
  ])
  const hasSlice = hasAny(c, ['slice', 'slicing', 'shred', 'shredding', 'cut', 'cutting', 'razor', 'pieces', 'slash', 'slashing'])
  const hasDirection = hasAny(c, ['front of me', 'direct front', 'forward', 'ahead'])
  const hasRing = hasAny(c, ['ring', 'circle', 'surround', 'surrounding'])
  const hasAround = hasAny(c, ['around me', 'around', 'orbit', 'orbiting', 'swirl', 'swirling', 'summon', 'summons', 'gather'])
  const hasBurst = hasAny(c, ['explode', 'explosion', 'detonate', 'nova', 'shockwave', 'slam', 'burst', 'black hole', 'impact', 'singularity', 'thunderbolt', 'thunderbolts', 'meteor', 'meteors'])
  const hasLarge = hasAny(c, ['large', 'giant', 'massive', 'standing', 'towering', 'colossal', 'heavy'])

  const particleShape = inferParticleShape(`${c} ${globalLower}`)
  const constructShape = inferConstructShape(c)

  // 1. Beams take strict precedence over directional words like "forward"
  if (hasBeam && !hasFirearm) {
    return {
      kind: 'BEAM_CHANNEL',
      spatial: 'FORWARD_CONE',
      direction: 'forward',
      particleShape,
      slicing: hasSlice,
      structuralClass: 'elemental_fluid',
      label: `Stage ${index + 1}: Channeled Beam`,
    }
  }

  // 1b. Manufactured firearms / rotary cannons (Case Study B & Composite Section 7)
  if (hasFirearm) {
    const isRotary = hasAny(c, ROTARY_WORDS)
    const isPistol = hasAny(c, PISTOL_WORDS)
    const weaponVariant = isRotary ? 'rotary' : isPistol ? 'pistol' : 'rifle'
    const rigTemplate = isRotary ? 'firearm_rotary_v1' : isPistol ? 'firearm_pistol_v1' : 'firearm_rifle_v1'
    const hasAttachedFlame = hasFlame || hasAny(c, ['shoots', 'firing', 'spits', 'blasts', 'sprays'])
    return {
      kind: 'CONJURED_RIG',
      spatial: 'FORWARD_AIM',
      weaponVariant,
      rigTemplate,
      particleShape: hasFlame ? 'orb' : particleShape,
      slicing: false,
      attachedEmitter: hasAttachedFlame
        ? {
            attachSocket: 'bone_barrel_tip',
            kind: hasFlame ? 'flame_stream' : 'muzzle_burst',
            structuralClass: 'elemental_fluid',
            rigTemplate: 'procedural_flame_cone',
            silhouetteLock: 0.1,
            seamHardness: 0.0,
            allowStyleSteppedFPS: true,
          }
        : null,
      structuralClass: 'manufactured_rigid',
      scale: hasLarge ? 1.25 : 1.0,
      label: `Stage ${index + 1}: Conjured ${isRotary ? 'Rotary Minigun' : isPistol ? 'Tactical Pistol' : 'Tactical Firearm'}`,
    }
  }

  // 2. Constructs (walls, pillars, standing katanas, spears) take precedence unless explicitly slicing swarm
  if (hasConstruct && !(hasSwarm && hasSlice)) {
    const isWall = hasAny(c, ['wall', 'walls', 'shield', 'barrier'])
    const spatial = hasRing ? 'RING_AROUND_CASTER' : isWall ? 'FORWARD_WALL' : 'FLANKING_CORRIDOR'
    return {
      kind: 'CONSTRUCT_ARRAY',
      spatial,
      constructShape,
      particleShape,
      count: isWall ? 6 : hasLarge ? 12 : 8,
      scale: hasLarge ? 1.35 : 1.0,
      slicing: hasSlice,
      structuralClass: isWall || constructShape === 'blade' ? 'manufactured_rigid' : 'arcane_construct',
      label: `Stage ${index + 1}: ${hasLarge ? 'Large ' : ''}${isWall ? 'Construct Wall' : constructShape === 'blade' ? 'Standing Blades' : constructShape === 'spear' ? 'Rising Spears' : 'Construct Array'}`,
    }
  }

  // 2b. Standalone elemental flame plume/stream (Case Study A: Flickering Flame / Knitted Fire)
  if (hasFlame && !hasAround && !hasBurst && !hasSlice && hasAny(c, ['flicker', 'flickering', 'stream', 'plume', 'jet', 'knitted', 'knit', 'tongue', 'fire', 'flame'])) {
    return {
      kind: 'ELEMENTAL_FLAME',
      spatial: hasDirection ? 'FORWARD_CONE' : 'AROUND_CASTER',
      direction: hasDirection ? 'forward' : 'upward',
      particleShape: 'orb',
      slicing: false,
      structuralClass: 'elemental_fluid',
      label: `Stage ${index + 1}: Elemental Flame Plume`,
    }
  }

  // 3. High-velocity directional / slicing swarms (never triggered by plain "walk forward")
  if (hasSlice || (hasSwarm && hasDirection) || hasAny(c, ['swarm', 'millions', 'thousands', 'barrage', 'storm', 'blizzard'])) {
    return {
      kind: 'DIRECTIONAL_SWARM',
      spatial: hasDirection ? 'FORWARD_CONE' : 'OMNI_STORM',
      direction: hasDirection ? 'forward' : 'omni',
      particleShape,
      intensity: hasAny(c, ['millions', 'thousands', 'everything', 'pieces']) ? 1.6 : 1.2,
      slicing: hasSlice,
      label: `Stage ${index + 1}: High-Velocity ${particleShape === 'petal' ? 'Razor Petal' : particleShape === 'shard' ? 'Razor Shard' : 'Energy'} Swarm (${hasDirection ? 'Forward' : 'Omni'})`,
    }
  }

  // 4. Radial bursts / singularities / impacts
  if (hasBurst) {
    return {
      kind: 'RADIAL_BURST',
      spatial: 'OMNI_STORM',
      particleShape,
      slicing: false,
      label: `Stage ${index + 1}: Radial Impact Burst`,
    }
  }

  // 5. Swirling summon auras
  if (hasSwarm || hasAround) {
    return {
      kind: 'AURA_SWIRL',
      spatial: 'AROUND_CASTER',
      particleShape,
      slicing: false,
      label: `Stage ${index + 1}: Orbiting ${particleShape === 'petal' ? 'Petal' : particleShape === 'shard' ? 'Shard' : 'Mote'} Aura`,
    }
  }

  // 6. Neutral fallback (never spuriously slices)
  return {
    kind: 'RADIAL_BURST',
    spatial: 'OMNI_STORM',
    particleShape,
    slicing: false,
    label: `Stage ${index + 1}: Arcane Pulse`,
  }
}

function buildGeneratedTitle(palette, stages) {
  const prefix = palette.name.charAt(0).toUpperCase() + palette.name.slice(1)
  const rigStage = stages.find(s => s.kind === 'CONJURED_RIG')
  const hasFlameStage = stages.some(s => s.kind === 'ELEMENTAL_FLAME')
  const hasBlades = stages.some(s => s.kind === 'CONSTRUCT_ARRAY' && s.constructShape === 'blade')
  const hasWall = stages.some(s => s.kind === 'CONSTRUCT_ARRAY' && s.spatial === 'FORWARD_WALL')
  const hasBeam = stages.some(s => s.kind === 'BEAM_CHANNEL')
  const hasSwarm = stages.some(s => s.kind === 'DIRECTIONAL_SWARM')
  if (rigStage) {
    const gunName = rigStage.weaponVariant === 'rotary' ? 'Rotary Minigun' : rigStage.weaponVariant === 'pistol' ? 'Tactical Pistol' : 'Tactical Carbine'
    return rigStage.attachedEmitter ? `${prefix} ${gunName} (${stages.length}-Stage)` : `Conjured ${gunName} (${stages.length}-Stage)`
  }
  if (hasFlameStage) return `${prefix} Flame Stream (${stages.length}-Stage)`
  if (hasBlades && hasSwarm) return `${prefix} Blade Swarm (${stages.length}-Stage)`
  if (hasBeam) return `${prefix} Beam Channel (${stages.length}-Stage)`
  if (hasWall) return `${prefix} Wall Construct (${stages.length}-Stage)`
  if (hasBlades) return `${prefix} Blade Colonnade (${stages.length}-Stage)`
  if (hasSwarm) return `${prefix} Razor Tempest (${stages.length}-Stage)`
  return `${prefix} Domain Choreography (${stages.length}-Stage)`
}

/**
 * Compiles ANY natural-language anime/supernatural power description into a
 * schema-compatible CompiledSpell + generic data-driven multi-stage choreography.
 */
export function compileNaturalLanguagePower(prompt, { vramParticleCap = 400 } = {}) {
  if (typeof prompt !== 'string') {
    throw new TypeError('compileNaturalLanguagePower requires a string prompt')
  }
  const rawPrompt = prompt.trim()
  if (!rawPrompt) {
    throw new Error('compileNaturalLanguagePower requires a non-empty prompt')
  }

  const lower = rawPrompt.toLowerCase()
  const palette = inferPalette(lower)
  const clauses = splitPromptIntoClauses(rawPrompt)
  const effectiveClauses = clauses.length > 0 ? clauses : [rawPrompt]
  const n = effectiveClauses.length

  const stages = effectiveClauses.map((clause, idx) => {
    const spec = classifyClause(clause, idx, lower)
    const span = 1 / n
    const startFrac = Number(Math.max(0, idx * span - (idx > 0 ? 0.04 : 0)).toFixed(3))
    const endFrac = Number(Math.min(1, (idx + 1) * span + (idx < n - 1 ? 0.05 : 0)).toFixed(3))
    return {
      stageIndex: idx + 1,
      rawClause: clause,
      startFrac,
      endFrac,
      shatterPrevious: false,
      ...spec,
    }
  })

  // Only set shatterPrevious when a DIRECTIONAL_SWARM comes AFTER a CONSTRUCT_ARRAY
  for (let i = 1; i < stages.length; i += 1) {
    if (stages[i].kind === 'DIRECTIONAL_SWARM' && stages.slice(0, i).some(prev => prev.kind === 'CONSTRUCT_ARRAY')) {
      stages[i].shatterPrevious = true
    }
  }

  // Derive 7-axis SpellTokens strictly from prompt features (including plurals)
  const tokens = []
  if (hasAny(lower, ['fire', 'fires', 'fireball', 'fireballs', 'flame', 'flames', 'flaming', 'blazing', 'lava', 'magma', 'solar', 'ember', 'embers', 'inferno', 'meteor', 'meteors'])) {
    tokens.push('FIRE')
  }
  if (hasAny(lower, ['water', 'waters', 'tidal', 'ocean', 'aqua', 'rain', 'tsunami'])) tokens.push('WATER')
  if (hasAny(lower, ['ice', 'icy', 'frost', 'freeze', 'freezing', 'glacier', 'glaciers', 'snow', 'blizzard', 'crystal', 'crystals', 'icicle', 'icicles'])) {
    tokens.push('ICE')
  }
  if (hasAny(lower, ['earth', 'stone', 'stones', 'rock', 'rocks', 'boulder', 'boulders', 'lava', 'pillar', 'pillars', 'ground', 'obsidian', 'tectonic'])) {
    tokens.push('EARTH')
  }
  if (hasAny(lower, ['wind', 'air', 'gale', 'petal', 'petals', 'pedal', 'pedals', 'blossom', 'blossoms', 'sakura', 'storm', 'swirl', 'swirling'])) {
    tokens.push('WIND')
  }
  if (hasAny(lower, ['lightning', 'thunder', 'thunderbolt', 'thunderbolts', 'shock', 'volt', 'volts', 'plasma', 'electric'])) {
    tokens.push('LIGHTNING')
  }
  if (hasAny(lower, ['katana', 'katanas', 'blade', 'blades', 'sword', 'swords', 'razor', 'slice', 'slicing', 'pieces', 'shred', 'force', 'black hole', 'gravity', ...FIREARM_WORDS])) {
    tokens.push('FORCE')
  }
  if (tokens.length === 0) tokens.push(palette.defaultElement)

  if (hasAny(lower, ['summon', 'summons', 'conjure', 'conjures', 'katana', 'katanas', 'blade', 'blades', 'sword', 'swords', 'millions', 'thousands', 'swarm', ...FIREARM_WORDS])) {
    tokens.push('SUMMON')
  }
  if (hasAny(lower, ['slice', 'slicing', 'slash', 'slashing', 'razor', 'storm', 'swarm', 'arc', 'wave', 'waves'])) {
    tokens.push('WAVE')
  }
  if (hasAny(lower, ['beam', 'beams', 'ray', 'rays', 'torrent', 'breath', 'laser', 'lasers', 'cannon'])) tokens.push('BEAM')
  if (hasAny(lower, ['wall', 'walls', 'pillar', 'pillars', 'block', 'blocks', 'cube', 'monolith'])) tokens.push('BLOCK')
  if (hasAny(lower, ['orb', 'orbs', 'sphere', 'ball', 'black hole'])) tokens.push('SPHERE')

  if (hasAny(lower, ['wall', 'walls'])) tokens.push('PROTECT_WALL')
  if (hasAny(lower, ['shield'])) tokens.push('PROTECT_SHIELD')
  if (hasAny(lower, ['dome', 'barrier'])) tokens.push('PROTECT_DOME')

  if (stages.length >= 3 || hasAny(lower, ['millions', 'everything', 'domain', 'realm', 'giant', 'large standing', 'black hole'])) {
    tokens.push('ILLUSION_DOMAIN')
    tokens.push('T5_DOMAIN')
  } else if (stages.length === 2 || hasAny(lower, ['burst', 'nova', 'explode', 'explosion', 'massive'])) {
    tokens.push('T4_BURST')
  } else if (hasAny(lower, ['chain', 'bounce', 'jump'])) {
    tokens.push('T3_CHAIN')
  } else if (hasAny(lower, ['pierce', 'lance', 'thrust'])) {
    tokens.push('T2_PIERCE')
  } else {
    tokens.push('T1_SNAP')
  }

  const dedupedTokens = Array.from(new Set(tokens))
  const safeCap = Math.max(1, Math.min(400, Number(vramParticleCap) || 400))
  const compiled = compileSpell(dedupedTokens, 1.2, Math.max(450, stages.length * 380), safeCap)
  const displayName = buildGeneratedTitle(palette, stages)
  const durationMs = Math.min(5400, Math.max(2200, 1400 * stages.length))

  // Unique prompt-scoped ID + signature so visually distinct prompts never collide
  const promptHash = fnv1aHex(`${lower}|${stages.map(s => `${s.kind}:${s.constructShape || s.particleShape}`).join(',')}`)
  const uniqueId = `${compiled.spell_id.slice(0, 55)}_${promptHash}`.slice(0, 64)

  const hasWallConstruct = stages.some(s => s.kind === 'CONSTRUCT_ARRAY' && s.spatial === 'FORWARD_WALL')
  const hasForwardSlice = stages.some(s => (s.kind === 'DIRECTIONAL_SWARM' && s.slicing && s.direction === 'forward') || s.kind === 'BEAM_CHANNEL')

  let voxelOp = compiled.voxel_op
  if (hasWallConstruct) {
    voxelOp = { action: 'PLACE_BLOCK', radius: 2.0, max_range: 12 }
  } else if (hasForwardSlice) {
    voxelOp = { action: 'CARVE_CYLINDER', radius: 3.0, max_range: 24 }
  }

  // Derive style-invariant structuralClass, structuralProfile, kineticProfile, styleOverrides & compositeParts
  const rigStage = stages.find(s => s.kind === 'CONJURED_RIG')
  const flameStage = stages.find(s => s.kind === 'ELEMENTAL_FLAME')
  const wallOrBladeStage = stages.find(s => s.kind === 'CONSTRUCT_ARRAY' && (s.spatial === 'FORWARD_WALL' || s.constructShape === 'blade'))
  const hasFlameTokens = hasAny(lower, FLAME_WORDS)

  let structuralClass = compiled.structuralClass || 'arcane_construct'
  let structuralProfile = compiled.structuralProfile
  let kineticProfile = compiled.kineticProfile
  let styleOverrides = compiled.styleOverrides || {}
  const compositeParts = []

  if (rigStage) {
    const isRotary = rigStage.weaponVariant === 'rotary'
    structuralClass = 'manufactured_rigid'
    structuralProfile = {
      rigTemplate: rigStage.rigTemplate,
      silhouetteLock: isRotary ? 0.95 : 0.92,
      seamHardness: 0.95,
      allowStyleSteppedFPS: false,
    }
    kineticProfile = {
      idle: { type: 'micro_hover_stabilized', amplitude: 0.01 },
      fire: {
        recoilCurve: isRotary ? 'rotary_continuous' : 'snappy_damped_spring',
        slideBlowbackDist: isRotary ? 0.05 : 0.08,
        muzzleFlashPrimitive: 'elemental_burst_short',
        ejectCasings: true,
        rotaryRpm: isRotary ? 1800 : 0,
        fireRateHz: isRotary ? 12.0 : 4.2,
      },
    }
    styleOverrides = {
      stepped_clay: { maxWobbleDisplacement: 0.002 },
      clay: { maxWobbleDisplacement: 0.002 },
      braided_cord: { stitchGaugeMultiplier: 2.5 },
      knit: { stitchGaugeMultiplier: 2.5 },
    }
    if (rigStage.attachedEmitter) {
      compositeParts.push({
        partId: hasFlameTokens ? 'secondary_flame_emitter' : 'secondary_muzzle_emitter',
        role: 'secondary_emitter',
        attachSocket: rigStage.attachedEmitter.attachSocket || 'bone_barrel_tip',
        structuralClass: 'elemental_fluid',
        structuralProfile: {
          rigTemplate: 'procedural_flame_cone',
          silhouetteLock: 0.1,
          seamHardness: 0.0,
          allowStyleSteppedFPS: true,
        },
        kineticProfile: {
          active: {
            advectionSpeed: 4.2,
            curlNoiseFrequency: 2.6,
            flickerFrequencies: [11.0, 17.3],
            tipPinchOff: true,
          },
        },
        primaryColor: palette.primary,
        coreColor: palette.secondary,
      })
    }
  } else if (flameStage || (hasFlameTokens && !wallOrBladeStage)) {
    structuralClass = 'elemental_fluid'
    structuralProfile = {
      rigTemplate: 'procedural_flame_cone',
      silhouetteLock: 0.15,
      seamHardness: 0.0,
      allowStyleSteppedFPS: true,
    }
    kineticProfile = {
      active: {
        advectionSpeed: 3.8,
        curlNoiseFrequency: 2.4,
        flickerFrequencies: [11.0, 17.3],
        tipPinchOff: true,
      },
    }
    styleOverrides = {}
  } else if (wallOrBladeStage) {
    structuralClass = 'manufactured_rigid'
    structuralProfile = {
      rigTemplate: wallOrBladeStage.constructShape === 'blade' ? 'manufactured_blade_v1' : 'manufactured_shield_v1',
      silhouetteLock: 0.9,
      seamHardness: 0.92,
      allowStyleSteppedFPS: false,
    }
    kineticProfile = {
      idle: { type: 'micro_hover_stabilized', amplitude: 0.01 },
    }
    styleOverrides = {
      stepped_clay: { maxWobbleDisplacement: 0.004 },
      braided_cord: { stitchGaugeMultiplier: 2.2 },
    }
  }

  return {
    ...compiled,
    spell_id: uniqueId,
    signature: `${compiled.signature}#${promptHash}`,
    display_name: displayName,
    prompt_source: rawPrompt,
    structuralClass,
    structuralProfile,
    kineticProfile,
    styleOverrides,
    compositeParts,
    vfx_threejs: {
      ...compiled.vfx_threejs,
      shader_preset: 'stage_choreography',
      primary_color: palette.primary,
      secondary_color: palette.secondary,
      max_particles: Math.min(safeCap, 400),
      point_light_intensity: Math.min(4.5, 2.2 + stages.length * 0.6),
    },
    voxel_op: voxelOp,
    choreography: {
      paletteName: palette.name,
      displayName,
      durationMs,
      shaderId: 'vfx_forge_stage_choreography',
      shaderPath: '/assets/shaders/vfx_forge_stage_choreography.glsl',
      palette: {
        primary: palette.primary,
        secondary: palette.secondary,
        emissive: palette.emissive,
        metal: palette.metal,
        edge: palette.edge,
      },
      instancedParticleBudget: Math.min(safeCap, 400),
      structuralClass,
      structuralProfile,
      kineticProfile,
      styleOverrides,
      compositeParts,
      stages,
    },
  }
}

function toSnakeStructuralProfile(sp) {
  if (!sp) return undefined
  return {
    rig_template: sp.rigTemplate || sp.rig_template || 'procedural_orb',
    silhouette_lock: Number(sp.silhouetteLock ?? sp.silhouette_lock ?? 0.5),
    seam_hardness: Number(sp.seamHardness ?? sp.seam_hardness ?? 0.5),
    allow_style_stepped_fps: Boolean(sp.allowStyleSteppedFPS ?? sp.allow_style_stepped_fps ?? true),
  }
}

function toSnakeKineticProfile(kp) {
  if (!kp || typeof kp !== 'object') return undefined
  const out = {}
  if (kp.idle) {
    out.idle = {
      type: kp.idle.type || 'micro_hover_stabilized',
      amplitude: Number(kp.idle.amplitude ?? 0.01),
    }
  }
  if (kp.fire) {
    out.fire = {
      recoil_curve: kp.fire.recoilCurve || kp.fire.recoil_curve || 'snappy_damped_spring',
      slide_blowback_dist: Number(kp.fire.slideBlowbackDist ?? kp.fire.slide_blowback_dist ?? 0.08),
      muzzle_flash_primitive: kp.fire.muzzleFlashPrimitive || kp.fire.muzzle_flash_primitive || 'elemental_burst_short',
      eject_casings: Boolean(kp.fire.ejectCasings ?? kp.fire.eject_casings ?? true),
      rotary_rpm: Number(kp.fire.rotaryRpm ?? kp.fire.rotary_rpm ?? 0),
      fire_rate_hz: Number(kp.fire.fireRateHz ?? kp.fire.fire_rate_hz ?? 4.2),
    }
  }
  if (kp.active) {
    out.active = {
      advection_speed: Number(kp.active.advectionSpeed ?? kp.active.advection_speed ?? 3.8),
      curl_noise_frequency: Number(kp.active.curlNoiseFrequency ?? kp.active.curl_noise_frequency ?? 2.4),
      flicker_frequencies: Array.isArray(kp.active.flickerFrequencies || kp.active.flicker_frequencies)
        ? [...(kp.active.flickerFrequencies || kp.active.flicker_frequencies)]
        : [11.0, 17.3],
      tip_pinch_off: Boolean(kp.active.tipPinchOff ?? kp.active.tip_pinch_off ?? true),
    }
  }
  return Object.keys(out).length > 0 ? out : undefined
}

function toSnakeStyleOverrides(overrides) {
  if (!overrides || typeof overrides !== 'object') return undefined
  const out = {}
  for (const [k, v] of Object.entries(overrides)) {
    if (!v || typeof v !== 'object') continue
    const entry = {}
    if (Number.isFinite(v.maxWobbleDisplacement ?? v.max_wobble_displacement)) {
      entry.max_wobble_displacement = Number(v.maxWobbleDisplacement ?? v.max_wobble_displacement)
    }
    if (Number.isFinite(v.stitchGaugeMultiplier ?? v.stitch_gauge_multiplier)) {
      entry.stitch_gauge_multiplier = Number(v.stitchGaugeMultiplier ?? v.stitch_gauge_multiplier)
    }
    if (Number.isFinite(v.deformationBudget ?? v.deformation_budget)) {
      entry.deformation_budget = Number(v.deformationBudget ?? v.deformation_budget)
    }
    if (Object.keys(entry).length > 0) out[k] = entry
  }
  return Object.keys(out).length > 0 ? out : undefined
}

/**
 * Exports any engine-compiled natural-language power as a Draft 2020-12
 * schema-valid native HexGenieOS spell JSON document.
 */
export function toNativeGrimoireSpell(compiled) {
  const c = compiled?.composition || {}
  const m = compiled?.mechanics || {}
  const v = compiled?.vfx_threejs || {}
  const vx = compiled?.voxel_op || {}
  const form = Array.isArray(c.forms) && c.forms.length > 0 ? c.forms[0] : c.form || 'WAVE'
  const statusType = Array.isArray(m.status_effects) && m.status_effects.length > 0 ? m.status_effects[0] : 'KNOCKBACK'

  const doc = {
    $schema: 'https://hexgenieos.local/schemas/spell-v1.json',
    spell_id: compiled.spell_id,
    display_name: compiled.display_name || compiled.spell_id,
    local_aliases: [compiled.display_name || compiled.spell_id],
    grammar_tokens: compiled.grammar_tokens,
    triggers: {
      voice_phrases: [String(compiled.display_name || compiled.spell_id).toLowerCase()],
      mediapipe_sequence: [
        { pose: 'FLAT_PALM_FLICK', hold_ms: 140 },
        { pose: 'VERTICAL_CHOP', hold_ms: 160 },
        { pose: 'DOMAIN_SIGN', hold_ms: 220 },
      ],
      aim_source: 'palm_vector',
    },
    composition: {
      elements: c.elements || ['FORCE'],
      compound_state: c.compound_state || 'FORCE',
      form,
      category: 'DAMAGE',
      tier: c.tier || 5,
      behavior: 'MULTI_STAGE_CHOREOGRAPHY',
    },
    mechanics: {
      base_damage: m.base_damage ?? 60,
      pierce_count: m.pierce_count ?? 10,
      chain_targets: m.chain_targets ?? 0,
      aoe_radius_voxels: m.aoe_radius_voxels ?? 3.5,
      knockback_impulse: m.knockback_impulse ?? 12.0,
      status_effect: { type: statusType, duration_sec: 3.0 },
      cast_time_ms: m.total_cast_time_ms ?? 900,
      cooldown_sec: m.cooldown_sec ?? 7.5,
    },
    vfx_threejs: {
      shader_preset: v.shader_preset || 'stage_choreography',
      primary_color: v.primary_color || '#38BDF8',
      core_color: v.secondary_color || '#E0F2FE',
      particle_emitter: `${compiled?.choreography?.paletteName || 'arcane'}_instanced`,
      point_light_intensity: v.point_light_intensity ?? 3.2,
      max_particles: Math.min(400, v.max_particles ?? 400),
    },
    voxel_op: {
      action: vx.action || 'NONE',
      radius: vx.radius ?? 2.0,
      max_range: vx.max_range ?? 20,
    },
  }

  if (compiled.structuralClass) doc.structural_class = compiled.structuralClass
  const sp = toSnakeStructuralProfile(compiled.structuralProfile)
  if (sp) doc.structural_profile = sp
  const kp = toSnakeKineticProfile(compiled.kineticProfile)
  if (kp) doc.kinetic_profile = kp
  const so = toSnakeStyleOverrides(compiled.styleOverrides)
  if (so) doc.style_overrides = so
  if (Array.isArray(compiled.compositeParts) && compiled.compositeParts.length > 0) {
    doc.composite_parts = compiled.compositeParts.map(part => {
      const p = {
        part_id: part.partId || part.part_id || 'secondary_emitter',
        role: part.role || 'secondary_emitter',
        attach_socket: part.attachSocket || part.attach_socket || 'bone_barrel_tip',
        structural_class: part.structuralClass || part.structural_class || 'elemental_fluid',
        structural_profile: toSnakeStructuralProfile(part.structuralProfile || part.structural_profile),
      }
      const pkp = toSnakeKineticProfile(part.kineticProfile || part.kinetic_profile)
      if (pkp) p.kinetic_profile = pkp
      if (part.primaryColor) p.primary_color = part.primaryColor
      if (part.coreColor) p.core_color = part.coreColor
      return p
    })
  }

  return doc
}
