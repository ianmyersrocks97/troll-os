// Stop-motion ASCII sprites, 8-directional octant selection, foreground hands, clamped VFX,
// and acoustic spatial cues for the CPU-only First-Person 2.5D & 2D Step-Grid world.
// Zero WebGL and zero external dependencies; mirrors actor-clock.mjs stepped exposure cadence.

export const SPRITE_CADENCE = Object.freeze({
  idle: 2,
  temple: 6,
  bot: 8,
  foe: 8,
  hands: 10,
  vfx: 10,
})

const TWO_PI = Math.PI * 2
const normalizeAngle = a => {
  let r = a % TWO_PI
  if (r > Math.PI) r -= TWO_PI
  if (r < -Math.PI) r += TWO_PI
  return r
}

/**
 * Discrete exposure frame index for stop-motion animation.
 * Returns 0 when reduced motion / still mode is active so animations hold cleanly.
 */
export function steppedFrame(timeSec, cadenceHz, frameCount, reduced = false) {
  if (reduced || !frameCount || frameCount <= 1 || !Number.isFinite(cadenceHz) || cadenceHz <= 0) return 0
  return Math.floor(Math.max(0, Number(timeSec) || 0) * cadenceHz) % frameCount
}

/**
 * Cylindrical billboarding angle theta = atan2(camX - entX, camZ - entZ)
 * mapped to 8 octants and 4 cardinal sprite facing keys (front | side_r | back | side_l).
 */
export function relativeFacingOctant(entityYaw, camX, camZ, entX, entZ) {
  const theta = Math.atan2(camX - entX, camZ - entZ)
  const rel = normalizeAngle(theta - (Number(entityYaw) || 0))
  const octant = Math.round(((rel + TWO_PI) % TWO_PI) / (Math.PI / 4)) % 8
  const absRel = Math.abs(rel)
  let facing = 'front'
  if (absRel > Math.PI * 0.75) facing = 'back'
  else if (absRel >= Math.PI * 0.25) facing = rel >= 0 ? 'side_r' : 'side_l'
  return {theta, rel, octant, facing}
}

const TEMPLE_FRAMES = Object.freeze([
  Object.freeze([
    '  .===.  ',
    ' /# * #\\ ',
    ' |: . :| ',
    ' |     | ',
    ' |     | ',
    '_|     |_',
  ]),
  Object.freeze([
    '  .*=*.  ',
    ' /#:+:#\\ ',
    ' |  *  | ',
    ' |:   :| ',
    ' |     | ',
    '_|     |_',
  ]),
  Object.freeze([
    '  .===.  ',
    ' /# o #\\ ',
    ' | * . | ',
    ' |  :  | ',
    ' |:   :| ',
    '_|     |_',
  ]),
  Object.freeze([
    '  +=*=+  ',
    ' /# . #\\ ',
    ' |: * :| ',
    ' | . . | ',
    ' |     | ',
    '_|     |_',
  ]),
])

const BOT_SPRITES = Object.freeze({
  front: Object.freeze([
    Object.freeze([' o ', '/|\\', '/ \\']),
    Object.freeze([' o ', '/|\\', ' | ']),
    Object.freeze([' o ', '\\|/', '/ \\']),
    Object.freeze([' o ', '/|]', ' \\ ']),
  ]),
  back: Object.freeze([
    Object.freeze([' @ ', '/#\\', '/ \\']),
    Object.freeze([' @ ', '/#\\', ' | ']),
    Object.freeze([' @ ', '[#]', '/ \\']),
    Object.freeze([' @ ', '/#\\', ' / ']),
  ]),
  side_r: Object.freeze([
    Object.freeze([' o ', ' |>', '/ \\']),
    Object.freeze([' o ', ' |>', ' | ']),
    Object.freeze([' o ', ' |}', '/ >']),
    Object.freeze([' o ', ' |>', ' /\\']),
  ]),
  side_l: Object.freeze([
    Object.freeze([' o ', '<| ', '/ \\']),
    Object.freeze([' o ', '<| ', ' | ']),
    Object.freeze([' o ', '{| ', '< \\']),
    Object.freeze([' o ', '<| ', '/\\ ']),
  ]),
})

const GLITCH_FRAMES = Object.freeze([
  Object.freeze([' *#* ', '#%@%#', ' % % ', '/* \\*']),
  Object.freeze(['#%@% ', ' *#*#', '%   %', '*\\ /*']),
  Object.freeze([' %#%*', '#*%@#', ' %#% ', '/ | \\']),
  Object.freeze(['#@*#%', '%#*@%', ' * * ', '\\ % /']),
])

const KRAKEN_FRAMES = Object.freeze([
  Object.freeze([
    '  .-*#%#*-.  ',
    ' /@ (o)(o) @\\',
    ' \\##*===*##/ ',
    '/\\ /|###|\\ /\\',
    '\\/  /   \\  \\/',
  ]),
  Object.freeze([
    '  .-*%@%*-.  ',
    ' /@ (O)(O) @\\',
    ' \\##*~~~*##/ ',
    '\\// |###| \\//',
    ' /  \\   /  \\ ',
  ]),
  Object.freeze([
    '  .-*#%#*-.  ',
    ' /@ (o)(O) @\\',
    ' \\%#*===*#%/ ',
    ' /\\/|###|\\/\\ ',
    '/  \\ / \\ /  \\',
  ]),
  Object.freeze([
    '  .-=#@#=-.  ',
    ' /@ (x)(x) @\\',
    ' \\%#*****#%/ ',
    '\\/\\ |###| /\\/',
    '\\  / \\ / \\  /',
  ]),
])

const GOD_FRAMES = Object.freeze([
  Object.freeze([' *+* ', ' /o\\ ', '=[#]=', ' / \\ ']),
  Object.freeze([' +*+ ', ' /o\\ ', '=[#]=', ' | | ']),
  Object.freeze([' .+. ', ' \\o/ ', '=[@]=', ' / \\ ']),
  Object.freeze([' *o* ', ' /o\\ ', '=[#]=', ' / \\ ']),
])

const PIN_FRAMES = Object.freeze({
  dial: Object.freeze(['.-.', '|o|', ' | ']),
  monitor: Object.freeze(['[===]', '|:::|', '  |  ']),
  button: Object.freeze([' _ ', '(O)', ' | ']),
})

const THING_SPRITES = Object.freeze({
  lamp: Object.freeze([' * ', '(|)', ' | ', '_|_']),
  chair: Object.freeze(['|  ', '|==', '| |']),
  table: Object.freeze(['_____', '| | |', '     ']),
  anvil: Object.freeze(['#### ', ' ==  ', '/##\\ ']),
  arch: Object.freeze(['/===\\', '|   |', '|   |']),
  bed: Object.freeze([' ___ ', '[===]', '|   |']),
  bookshelf: Object.freeze(['[###]', '[=%#]', '[#%#]']),
  default: Object.freeze(['.###.', '| & |', ' --- ']),
})

const HAND_FRAMES = Object.freeze({
  idle: Object.freeze([
    Object.freeze([
      {dx: -16, dy: -4, rows: ['  /^\\  ', ' (o|o) ', '  \\_/  ']},
      {dx: 9, dy: -4, rows: ['  /^\\  ', ' (o|o) ', '  \\_/  ']},
    ]),
    Object.freeze([
      {dx: -16, dy: -3, rows: ['  /^\\  ', ' (o|o) ', '  \\_/  ']},
      {dx: 9, dy: -3, rows: ['  /^\\  ', ' (o|o) ', '  \\_/  ']},
    ]),
  ]),
  walk: Object.freeze([
    Object.freeze([
      {dx: -17, dy: -5, rows: ['  /^\\  ', ' (o|o) ', '  \\_/  ']},
      {dx: 10, dy: -3, rows: ['  /^\\  ', ' (o|o) ', '  \\_/  ']},
    ]),
    Object.freeze([
      {dx: -15, dy: -3, rows: ['  /^\\  ', ' (o|o) ', '  \\_/  ']},
      {dx: 8, dy: -5, rows: ['  /^\\  ', ' (o|o) ', '  \\_/  ']},
    ]),
  ]),
  punch: Object.freeze([
    Object.freeze([
      {dx: -18, dy: -4, rows: ['  /^\\  ', ' (o|o) ', '  \\_/  ']},
      {dx: 6, dy: -6, rows: [' .###. ', ' |===| ', '  \\_/  ']},
    ]),
    Object.freeze([
      {dx: -18, dy: -3, rows: ['  /^\\  ', ' (o|o) ', '  \\_/  ']},
      {dx: 0, dy: -10, rows: [' .###. ', ' @#%#@ ', ' *===* ']},
    ]),
    Object.freeze([
      {dx: -16, dy: -4, rows: ['  /^\\  ', ' (o|o) ', '  \\_/  ']},
      {dx: 4, dy: -7, rows: [' .===. ', ' |o|o| ', '  \\_/  ']},
    ]),
    Object.freeze([
      {dx: -16, dy: -4, rows: ['  /^\\  ', ' (o|o) ', '  \\_/  ']},
      {dx: 9, dy: -4, rows: ['  /^\\  ', ' (o|o) ', '  \\_/  ']},
    ]),
  ]),
  guard: Object.freeze([
    Object.freeze([
      {dx: -8, dy: -8, rows: ['  /=\\  ', ' |##|  ', '  \\_/  ']},
      {dx: 1, dy: -8, rows: ['  /=\\  ', '  |##| ', '  \\_/  ']},
    ]),
    Object.freeze([
      {dx: -7, dy: -8, rows: ['  /=\\  ', ' |@@|  ', '  \\_/  ']},
      {dx: 0, dy: -8, rows: ['  /=\\  ', '  |@@| ', '  \\_/  ']},
    ]),
  ]),
  cast: Object.freeze([
    Object.freeze([
      {dx: -13, dy: -7, rows: [' . + . ', '  \\|/  ', '  (o)  ']},
      {dx: 6, dy: -7, rows: [' . + . ', '  \\|/  ', '  (o)  ']},
    ]),
    Object.freeze([
      {dx: -11, dy: -8, rows: [' + * + ', '  \\|/  ', '  (*)  ']},
      {dx: 4, dy: -8, rows: [' + * + ', '  \\|/  ', '  (*)  ']},
    ]),
    Object.freeze([
      {dx: -9, dy: -9, rows: ['  . .  ', ' + o + ', '  \\|/  ']},
      {dx: 2, dy: -9, rows: ['  . .  ', ' + o + ', '  \\|/  ']},
    ]),
    Object.freeze([
      {dx: -14, dy: -6, rows: ['  /^\\  ', ' (o|o) ', '  \\_/  ']},
      {dx: 7, dy: -6, rows: ['  /^\\  ', ' (o|o) ', '  \\_/  ']},
    ]),
  ]),
  build: Object.freeze([
    Object.freeze([
      {dx: -15, dy: -4, rows: ['  /^\\  ', ' (o|o) ', '  \\_/  ']},
      {dx: 8, dy: -7, rows: ['  [=]  ', '   |   ', '  (o)  ']},
    ]),
    Object.freeze([
      {dx: -15, dy: -4, rows: ['  /^\\  ', ' (o|o) ', '  \\_/  ']},
      {dx: 6, dy: -5, rows: ['  \\=/  ', '   |   ', '  (o)  ']},
    ]),
  ]),
})

// Clamped low-density radial spell VFX (9th Dawn Remake foreground opacity clamping).
const VFX_FRAMES = Object.freeze([
  Object.freeze([
    '   . .   ',
    '  +   +  ',
    '   . .   ',
  ]),
  Object.freeze([
    '  . + .  ',
    ' +  *  + ',
    '  . + .  ',
  ]),
  Object.freeze([
    ' .  +  . ',
    '+   .   +',
    ' .  +  . ',
  ]),
  Object.freeze([
    '  .   .  ',
    '    +    ',
    '  .   .  ',
  ]),
])

export function getEntitySprite(entity, {timeSec = 0, camX = 0, camZ = 0, reduced = false} = {}) {
  const kind = entity?.kind || 'thing'
  if (kind === 'temple') {
    const idx = steppedFrame(timeSec, SPRITE_CADENCE.temple, TEMPLE_FRAMES.length, reduced)
    return {rows: TEMPLE_FRAMES[idx], frame: idx, facing: 'front', ink: entity.colour || '#c9a2ff'}
  }
  if (kind === 'bot') {
    const {facing} = relativeFacingOctant(entity.yaw || 0, camX, camZ, entity.x, entity.z)
    const set = BOT_SPRITES[facing] || BOT_SPRITES.front
    const moving = entity.state === 'FETCH' || entity.state === 'DEPOSIT' || entity.moving
    const idx = moving || entity.state === 'WORK'
      ? steppedFrame(timeSec, SPRITE_CADENCE.bot, set.length, reduced)
      : 0
    const ink = entity.state === 'BLOCKED' ? '#ff5d7c' : entity.colour || '#6ff0da'
    return {rows: set[idx], frame: idx, facing, ink}
  }
  if (kind === 'foe') {
    const isBoss = entity.isBoss || entity.id === 'kraken'
    const frames = isBoss ? KRAKEN_FRAMES : GLITCH_FRAMES
    const idx = steppedFrame(timeSec, SPRITE_CADENCE.foe, frames.length, reduced)
    return {rows: frames[idx], frame: idx, facing: 'front', ink: isBoss ? '#ff8a9c' : '#ff5d7c'}
  }
  if (kind === 'god') {
    const idx = steppedFrame(timeSec, SPRITE_CADENCE.idle, GOD_FRAMES.length, reduced)
    return {rows: GOD_FRAMES[idx], frame: idx, facing: 'front', ink: entity.colour || '#ffc27a'}
  }
  if (kind === 'pin') {
    const rows = PIN_FRAMES[entity.widget] || PIN_FRAMES.monitor
    return {rows, frame: 0, facing: 'front', ink: '#8fe6ff'}
  }
  const rows = THING_SPRITES[entity.item] || THING_SPRITES.default
  return {rows, frame: 0, facing: 'front', ink: entity.colour || '#ffc27a'}
}

export function getHandFrame(action = 'idle', timeSec = 0, reduced = false) {
  const key = Object.hasOwn(HAND_FRAMES, action) ? action : 'idle'
  const frames = HAND_FRAMES[key]
  const cadence = key === 'idle' ? SPRITE_CADENCE.idle : SPRITE_CADENCE.hands
  const idx = steppedFrame(timeSec, cadence, frames.length, reduced)
  return {action: key, frame: idx, hands: frames[idx]}
}

export function getSpellRingFrame(timeSec = 0, reduced = false) {
  const idx = steppedFrame(timeSec, SPRITE_CADENCE.vfx, VFX_FRAMES.length, reduced)
  return {frame: idx, rows: VFX_FRAMES[idx]}
}

export function getAcousticCue(entity, dist) {
  if (!entity || dist > 16) return null
  if (entity.kind === 'foe') return entity.isBoss ? '[ROAR]' : '[WARN]'
  if (entity.kind === 'bot') {
    if (entity.state === 'BLOCKED') return '[HALT]'
    if (entity.state === 'WORK') return '[WORK]'
    if (entity.state === 'FETCH' || entity.state === 'DEPOSIT') return '[CLANK]'
    return null
  }
  if (entity.kind === 'temple') return dist <= 10 ? '[HUM]' : null
  return null
}

export function spriteHasActionMotion(action, entities = []) {
  if (action && action !== 'idle') return true
  return entities.some(e =>
    e.kind === 'temple' ||
    e.kind === 'foe' ||
    (e.kind === 'bot' && (e.state === 'WORK' || e.state === 'FETCH' || e.state === 'DEPOSIT' || e.moving))
  )
}
