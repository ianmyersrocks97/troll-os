/**
 * "Code-as-Magic" input grammar parser mapping spoken words (faster-whisper)
 * and 21-landmark MediaPipe hand poses into canonical HexGenieOS SpellTokens,
 * plus exact Grimoire voice-phrase & alias matching.
 */

export const SPOKEN_WORD_TO_TOKEN = Object.freeze({
  // Elements
  ignis: 'FIRE',
  fire: 'FIRE',
  flame: 'FIRE',
  aqua: 'WATER',
  water: 'WATER',
  glacis: 'ICE',
  ice: 'ICE',
  frost: 'ICE',
  aero: 'WIND',
  wind: 'WIND',
  gale: 'WIND',
  volt: 'LIGHTNING',
  shock: 'LIGHTNING',
  lightning: 'LIGHTNING',
  terra: 'EARTH',
  rock: 'EARTH',
  earth: 'EARTH',
  kine: 'FORCE',
  force: 'FORCE',
  // Forms
  dart: 'BOLT',
  bolt: 'BOLT',
  orb: 'SPHERE',
  sphere: 'SPHERE',
  cube: 'BLOCK',
  block: 'BLOCK',
  ray: 'BEAM',
  beam: 'BEAM',
  arc: 'WAVE',
  wave: 'WAVE',
  zone: 'ZONE',
  coat: 'COAT',
  summon: 'SUMMON',
  // Tiers / Behaviors
  snap: 'T1_SNAP',
  pierce: 'T2_PIERCE',
  chain: 'T3_CHAIN',
  nova: 'T4_BURST',
  burst: 'T4_BURST',
  realm: 'T5_DOMAIN',
  domain: 'T5_DOMAIN',
  // Utilities
  ward: 'PROTECT_SHIELD',
  shield: 'PROTECT_SHIELD',
  wall: 'PROTECT_WALL',
  dome: 'PROTECT_DOME',
  step: 'MOVE_DASH',
  dash: 'MOVE_DASH',
  blink: 'MOVE_BLINK',
  launch: 'MOVE_LAUNCH',
  glide: 'MOVE_GLIDE',
  veil: 'ILLUSION_CLOAK',
  cloak: 'ILLUSION_CLOAK',
  clone: 'ILLUSION_CLONE',
  flash: 'ILLUSION_FLASH',
})

export const MEDIAPIPE_POSE_TO_TOKEN = Object.freeze({
  OPEN_PALM_UP: 'FIRE',
  OPEN_PALM_WAVE: 'WATER',
  PINCH_CLAW: 'ICE',
  FLAT_PALM_FLICK: 'WIND',
  HORNS: 'LIGHTNING',
  CLOSED_FIST: 'EARTH',
  FLAT_PALM_PUSH: 'FORCE',
  INDEX_POINT: 'BOLT',
  CUPPED_HAND: 'SPHERE',
  BOX_FRAME: 'BLOCK',
  TWO_FINGER_POINT: 'BEAM',
  VERTICAL_CHOP: 'WAVE',
  QUICK_RELEASE: 'T1_SNAP',
  FORWARD_JAB: 'T2_PIERCE',
  ZIGZAG_FLICK: 'T3_CHAIN',
  FIST_TO_SPLAY: 'T4_BURST',
  DOMAIN_SIGN: 'T5_DOMAIN',
  FOREARM_WARD: 'PROTECT_SHIELD',
  THUMB_FLICK: 'MOVE_DASH',
  // Aligned 1-to-1 with spoken "veil" -> ILLUSION_CLOAK
  TWO_FINGERS_EYES: 'ILLUSION_CLOAK',
  CLONE_SIGN: 'ILLUSION_CLONE',
})

function normalizePhrase(phrase) {
  return String(phrase || '')
    .toLowerCase()
    .replace(/[^a-z0-9\s_-]/g, ' ')
    .replace(/\s+/g, ' ')
    .trim()
}

/**
 * Matches a spoken phrase against exact Grimoire `voice_phrases`,
 * `display_name`, or `local_aliases` before generic word-by-word parsing.
 */
export function matchGrimoirePhrase(phrase, grimoireSpells = []) {
  const norm = normalizePhrase(phrase)
  if (!norm || !Array.isArray(grimoireSpells)) return null
  for (const spell of grimoireSpells) {
    if (!spell || typeof spell !== 'object') continue
    const candidates = [
      ...(Array.isArray(spell.triggers?.voice_phrases) ? spell.triggers.voice_phrases : []),
      ...(Array.isArray(spell.local_aliases) ? spell.local_aliases : []),
      spell.display_name,
    ]
    for (const cand of candidates) {
      if (cand && normalizePhrase(cand) === norm) {
        return spell
      }
    }
  }
  return null
}

/**
 * Parses a spoken faster-whisper transcript (e.g. "ignis ray realm") into
 * ordered SpellTokens using own-property lookup (prototype-pollution safe).
 */
export function parseSpokenSpell(phrase) {
  const norm = normalizePhrase(phrase)
  if (!norm) return []
  const words = norm.split(' ').filter(Boolean)
  const tokens = []
  for (const word of words) {
    if (Object.hasOwn(SPOKEN_WORD_TO_TOKEN, word)) {
      tokens.push(SPOKEN_WORD_TO_TOKEN[word])
    }
  }
  return tokens
}

/**
 * Maps a MediaPipe 21-landmark pose name into a SpellToken (own-property safe).
 */
export function mapMediaPipePose(poseName) {
  if (!poseName || typeof poseName !== 'string') return null
  const key = poseName.trim().toUpperCase()
  return Object.hasOwn(MEDIAPIPE_POSE_TO_TOKEN, key) ? MEDIAPIPE_POSE_TO_TOKEN[key] : null
}

/**
 * Feeds a full spoken phrase (matching Grimoire phrases first, then Code-as-Magic
 * tokens) into a RhythmCastBuffer cleanly, resetting the buffer on any error.
 */
export function castSpokenPhrase(
  buffer,
  phrase,
  { startMs = 1000, stepMs = 380, confidence = 0.94, vramParticleCap = 400, grimoireSpells = [] } = {},
) {
  const matched = matchGrimoirePhrase(phrase, grimoireSpells)
  if (matched) {
    const tokens = Array.isArray(matched.grammar_tokens) ? matched.grammar_tokens : []
    let t = startMs
    let lastT = startMs
    try {
      for (const token of tokens) {
        const res = buffer.pushToken({ token, source: 'VOICE', timestampMs: t, confidence })
        if (res?.status === 'FIZZLE_TOO_SLOW') return res
        lastT = t
        t += stepMs
      }
      const cast = buffer.releaseCast(lastT, { vramParticleCap })
      if (cast?.status === 'CAST_READY') {
        return { status: 'CAST_READY', spell: matched, compiled: cast.spell, masteryLevel: cast.masteryLevel, matchedGrimoire: true }
      }
      return cast
    } catch (err) {
      buffer.reset()
      return { status: 'ERROR', error: String(err?.message || err), phrase }
    }
  }

  const tokens = parseSpokenSpell(phrase)
  if (tokens.length === 0) {
    return { status: 'UNRECOGNIZED_PHRASE', phrase }
  }
  let t = startMs
  let lastT = startMs
  try {
    for (const token of tokens) {
      const res = buffer.pushToken({ token, source: 'VOICE', timestampMs: t, confidence })
      if (res?.status === 'FIZZLE_TOO_SLOW') return res
      lastT = t
      t += stepMs
    }
    return buffer.releaseCast(lastT, { vramParticleCap })
  } catch (err) {
    buffer.reset()
    return { status: 'ERROR', error: String(err?.message || err), phrase }
  }
}
