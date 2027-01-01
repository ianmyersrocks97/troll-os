// Snapshot-driven BFS navigation, holdAck/finish mapping, and contextual objective
// actions across all 34 unaltered Horror Haunt engines. Pure zero-THREE module.

export function bfsPath(nodes, fromId, toId, blockedEdges = null) {
  if (!Array.isArray(nodes) || !fromId || !toId) return []
  if (fromId === toId) return []
  const byId = new Map(nodes.map(n => [n.id, n]))
  if (!byId.has(fromId) || !byId.has(toId)) return []
  const blocked = new Set()
  if (Array.isArray(blockedEdges)) {
    for (const e of blockedEdges) {
      const a = Array.isArray(e) ? e[0] : (e?.from || e?.a)
      const b = Array.isArray(e) ? e[1] : (e?.to || e?.b)
      if (a && b) {
        blocked.add(`${a}|${b}`)
        blocked.add(`${b}|${a}`)
      }
    }
  }
  const prev = new Map([[fromId, null]])
  const queue = [fromId]
  while (queue.length) {
    const cur = queue.shift()
    const node = byId.get(cur)
    const conns = node?.connections || []
    for (const next of conns) {
      const target = byId.get(next)
      if (!target || target.forbidden || prev.has(next) || blocked.has(`${cur}|${next}`)) continue
      prev.set(next, cur)
      if (next === toId) {
        const path = []
        let step = next
        while (step && step !== fromId) {
          path.unshift(step)
          step = prev.get(step)
        }
        return path
      }
      queue.push(next)
    }
  }
  return []
}

// Explicit per-haunt finish command mapping (prevents any cross-haunt prefix collisions,
// e.g. sage-place -> finishPlaceWard vs drowned place -> finishPlace).
const HAUNT_FINISH_OVERRIDES = Object.freeze({
  moult: Object.freeze({
    moultEvidence: 'finishEvidence',
    moultThaw: 'finishThaw',
    moultName: 'finishTrueName',
    moultTruename: 'finishTrueName',
    evidence: 'finishEvidence',
    thaw: 'finishThaw',
    name: 'finishTrueName',
    truename: 'finishTrueName',
  }),
  sage: Object.freeze({
    sagePlace: 'finishPlaceWard',
    sagePlaceward: 'finishPlaceWard',
    sageWard: 'finishWard',
    sageBanish: 'finishBanish',
    sageBless: 'finishBlessStone',
    sageBlessstone: 'finishBlessStone',
    place: 'finishPlaceWard',
    placeward: 'finishPlaceWard',
    ward: 'finishWard',
    banish: 'finishBanish',
    bless: 'finishBlessStone',
    blessstone: 'finishBlessStone',
  }),
  cerberus: Object.freeze({
    cerberusTribute: 'finishCerberusTribute',
    cerberusGate: 'finishGatePass',
    cerberusGatepass: 'finishGatePass',
    cerberusMirror: 'finishMirrorBanish',
    cerberusMirrorbanish: 'finishMirrorBanish',
    tribute: 'finishCerberusTribute',
    gate: 'finishGatePass',
    mirror: 'finishMirrorBanish',
  }),
  troll: Object.freeze({
    trollBless: 'finishBlessStone',
    trollCircuit: 'finishTrollCircuit',
    trollCrossing: 'finishTrollCrossing',
    bless: 'finishBlessStone',
    circuit: 'finishTrollCircuit',
    crossing: 'finishTrollCrossing',
  }),
  fairy: Object.freeze({
    fairyBanish: 'finishFairyBanish',
    banish: 'finishFairyBanish',
  }),
  demon: Object.freeze({
    demonLoophole: 'finishLoophole',
    demonBanish: 'finishBanish',
    loophole: 'finishLoophole',
    banish: 'finishBanish',
  }),
  shoggoth: Object.freeze({
    shoggothCircle: 'finishCircle',
    shoggothMirror: 'finishMirror',
    shoggothTouch: 'finishCure',
    shoggothYield: 'finishCure',
    circle: 'finishCircle',
    mirror: 'finishMirror',
    touch: 'finishCure',
    yield: 'finishCure',
    cure: 'finishCure',
  }),
  mimic: Object.freeze({
    mimicCall: 'finishCall',
    mimicCut: 'finishCut',
    mimicCapture: 'finishCapture',
    mimicCore: 'finishCore',
    mimicDefuse: 'finishDefuse',
  }),
})

const HOLD_FINISH_MAP = Object.freeze({
  garlic: 'finishGarlic',
  crucifix: 'finishCrucifixHold',
  crucifixhold: 'finishCrucifixHold',
  seal: 'finishSeal',
  defuse: 'finishDefuse',
  wipe: 'finishWipe',
  salt: 'finishSalt',
  pour: 'finishPour',
  place: 'finishPlace',
  clownstrike: 'finishClownStrike',
  restraint: 'finishRestraint',
  tribute: 'finishCerberusTribute',
  cerberustribute: 'finishCerberusTribute',
  gatepass: 'finishGatePass',
  mirrorbanish: 'finishMirrorBanish',
  fairybanish: 'finishFairyBanish',
  loophole: 'finishLoophole',
  banish: 'finishBanish',
  blessstone: 'finishBlessStone',
  circuit: 'finishTrollCircuit',
  trollcircuit: 'finishTrollCircuit',
  crossing: 'finishTrollCrossing',
  trollcrossing: 'finishTrollCrossing',
  cutweb: 'finishCutWeb',
  board: 'finishBoard',
  placeward: 'finishPlaceWard',
  ward: 'finishWard',
  circle: 'finishCircle',
  light: 'finishLight',
  clear: 'finishClear',
  mirror: 'finishMirror',
  thaw: 'finishThaw',
  burn: 'finishBurn',
  core: 'finishCore',
  cut: 'finishCut',
  cure: 'finishCure',
  evidence: 'finishEvidence',
  truename: 'finishTrueName',
  lamp: 'finishLamp',
  wish: 'finishWish',
  call: 'finishCall',
  capture: 'finishCapture',
  door: 'finishDoor',
  rite: 'finishRite',
  pull: 'finishPull',
  thread: 'layThread',
  deliver: 'finishDelivery',
  delivery: 'finishDelivery',
  demonloophole: 'finishLoophole',
  demonbanish: 'finishBanish',
  web: 'finishCutWeb',
})

const OPEN_ENDED_HOLDS = new Set([
  'demoncircle',
  'deeponecircle',
  'starcircle',
  'lampopen',
  'mechwatch',
  'fairyward',
  'trollward',
])

const HAUNT_HOLD_PREFIX_RE = /^(flood|camazotz|jack|crimsonjack|deepone|demon|guardian|hanged|kraken|lamp|leviathan|llorona|mech|mimic|moult|pharaoh|sage|scarecrow|shoggoth|star|starspawn|fairy|troll|cerberus|clown)/

const ATTEMPT_ID_HAUNTS = new Set([
  'llorona', 'hanged', 'shoggoth', 'camazotz', 'scarecrow', 'mimic',
  'deep-one', 'star-spawn', 'crimson-jack', 'lamp', 'sage', 'moult',
])

const SAGE_FRAGMENT_NODES = Object.freeze(['hall', 'corner-a', 'corner-b'])

function normKind(kindRaw) {
  return String(kindRaw || '').toLowerCase().replace(/[^a-z]/g, '')
}

function camelKind(kindRaw) {
  const parts = String(kindRaw || '').toLowerCase().split(/[^a-z]+/).filter(Boolean)
  if (!parts.length) return ''
  return parts[0] + parts.slice(1).map(p => p[0].toUpperCase() + p.slice(1)).join('')
}

export function extractAttemptId(hauntType, snap) {
  const h = snap?.haunt
  if (!h) return null
  if (hauntType === 'crimson-jack') return h.rite?.attemptId ?? null
  if (hauntType === 'lamp') return h.wish?.attemptId ?? null
  if (hauntType === 'moult') return h.vote?.attemptId ?? null
  if (hauntType === 'scarecrow') return h.scarecrow?.attemptId ?? null
  if (hauntType === 'mimic') {
    const raw = h.calls?.attemptId ?? h.calls?.attempt ?? h.attemptId ?? h.attempt
    return raw !== undefined && raw !== null ? raw : null
  }
  if (hauntType === 'sage') {
    return h.name?.attemptId ?? h.naming?.attemptId ?? h.ritual?.attemptId ?? null
  }
  return h.ritual?.attemptId ?? h.attemptId ?? null
}

export function isHoldReadyToFinish(hauntType, hold, snap = null, nowMs = null) {
  if (!hold || typeof hold !== 'object') return false
  const norm = normKind(hold.kind)
  const atMs = Number.isFinite(snap?.at) ? snap.at : (Number.isFinite(nowMs) ? nowMs : 0)
  if (hauntType === 'shoggoth' && norm === 'shoggothcircle' && snap?.haunt?.ritual?.stage === 'banish') return false
  if (hauntType === 'hanged' && norm === 'hangedlight') {
    const rit = snap?.haunt?.ritual
    if (rit?.cutLive !== true) return false
    if (Number.isFinite(rit?.cutMs) && Number.isFinite(rit?.cutCreditMs)) {
      return rit.cutCreditMs >= rit.cutMs && (!Number.isFinite(rit?.lightMs) || rit.lightCreditMs >= rit.lightMs)
    }
    return Number.isFinite(rit?.cutReadyRemainingMs) && rit.cutReadyRemainingMs > 0
  }
  if (hauntType === 'shoggoth' && (norm === 'shoggothtouch' || norm === 'shoggothyield')) {
    const cure = snap?.haunt?.ritual?.cure
    if (cure && Number.isFinite(cure.durationMs) && cure.durationMs > 0 && Number.isFinite(cure.creditMs)) {
      return cure.creditMs >= cure.durationMs
    }
    if (Number.isFinite(hold.remainingMs)) return hold.remainingMs <= 0
    return false
  }
  if (hauntType === 'pharaoh' && (norm === 'pharaohburn' || norm === 'burn')) {
    const b = snap?.haunt?.burn
    if (b && Number.isFinite(b.durationMs) && Number.isFinite(b.overlapMs)) {
      return Boolean(b.overlapActive) && b.overlapMs >= b.durationMs
    }
    return false
  }
  if (hauntType === 'kraken' && norm === 'krakenlight') {
    const w = snap?.haunt?.window
    if (w && Number.isFinite(w.needMs) && Number.isFinite(w.overlapMs) && Number.isFinite(w.hitsNeeded) && Number.isFinite(w.hits)) {
      return w.overlapMs >= w.needMs && w.hits >= w.hitsNeeded && snap?.haunt?.crush?.state === 'cleared'
    }
  }
  const isTimed = (Number.isFinite(hold.completeAt) && Number.isFinite(hold.startedAt) && hold.completeAt > hold.startedAt)
    || (Number.isFinite(hold.progress) && hold.progress >= 1)
    || (Number.isFinite(hold.remainingMs))
  if (!isTimed) return false
  const rem = Number.isFinite(hold.remainingMs)
    ? hold.remainingMs
    : (Number.isFinite(hold.completeAt) ? hold.completeAt - atMs : (hold.progress >= 1 ? 0 : Infinity))
  return rem <= 0
}

export function finishCommandForHold(hauntType, hold, snap = null) {
  if (!hold || typeof hold !== 'object') return null
  const kindRaw = String(hold.kind || '')
  const norm = normKind(kindRaw)
  const camel = camelKind(kindRaw)
  const attemptId = extractAttemptId(hauntType, snap)
  const attExtra = attemptId !== null && attemptId !== undefined ? {attemptId} : {}

  if (hauntType === 'hanged' && norm === 'hangedlight') {
    if (snap?.haunt?.ritual?.cutLive === true) {
      return {type: 'finishCut', ...(hold.id ? {channelId: hold.id} : {}), ...attExtra}
    }
    return null
  }
  if (OPEN_ENDED_HOLDS.has(norm) || (hauntType === 'hunter' && norm === 'mirror')) {
    return null
  }
  if (hauntType === 'shoggoth' && norm === 'shoggothcircle' && snap?.haunt?.ritual?.stage === 'banish') {
    return null
  }
  if (hauntType === 'minotaur' && (hold.offeringId || !hold.kind || norm === 'deliver' || norm === 'delivery')) {
    return {type: 'finishDelivery', ...(hold.id ? {channelId: hold.id} : {})}
  }

  // Per-haunt override check first (prevents cross-haunt collisions like sage-place vs drowned place)
  const overrideTable = HAUNT_FINISH_OVERRIDES[hauntType]
  let type = overrideTable ? (overrideTable[camel] || overrideTable[norm] || null) : null
  if (!type) {
    type = HOLD_FINISH_MAP[norm] || null
  }
  if (!type && norm) {
    const stripped = norm.replace(HAUNT_HOLD_PREFIX_RE, '')
    if (stripped) {
      type = (overrideTable && overrideTable[stripped]) || HOLD_FINISH_MAP[stripped] || null
    }
  }
  if (!type && kindRaw) {
    const tail = kindRaw.includes('-') ? kindRaw.split('-').slice(1).join('-') : kindRaw
    const tc = camelKind(tail)
    if (tc) type = 'finish' + tc[0].toUpperCase() + tc.slice(1)
  }
  if (!type) return null

  // For shoggoth touch/yield, emit finishCure only with channelId + attemptId
  if (hauntType === 'shoggoth' && (norm === 'shoggothtouch' || norm === 'shoggothyield')) {
    const extra = {}
    if (hold.id) extra.channelId = hold.id
    Object.assign(extra, attExtra)
    return {type: 'finishCure', ...extra}
  }

  const extra = {}
  if (hold.id) extra.channelId = hold.id
  if (hold.nodeId) extra.nodeId = hold.nodeId
  if (hold.itemId) extra.itemId = hold.itemId
  if (ATTEMPT_ID_HAUNTS.has(hauntType)) Object.assign(extra, attExtra)
  if (hauntType === 'minotaur' && norm === 'thread') return {type: 'layThread', ...extra}
  return {type, ...extra}
}

const BOSS_HIT_BY_HAUNT = Object.freeze({
  minotaur: 'hitMinotaur',
  dracula: 'hitDracula',
  queen: 'hitQueen',
  talos: 'hitTalos',
  golem: 'hitGolem',
  drowned: 'hitDrowned',
  clown: 'hitClown',
  werewolf: 'hitWerewolf',
  cerberus: 'hitCerberus',
  fairy: 'hitFairy',
  demon: 'hitDemon',
  troll: 'hitTroll',
})

// Exact objective node IDs per haunt (mirrored from read-only engine constants).
// NOTE: NEVER attach inv[0] as itemId blindly; engines auto-select the required item type when omitted.
const HAUNT_RITES = Object.freeze({
  minotaur: [{id: 'pickThread', label: 'Pick Thread', node: 'corner-a'}, {id: 'layThread', label: 'Lay Thread', node: 'hall'}],
  dracula: [
    {id: 'placeGarlic', label: 'Place Garlic (tribute-door)', node: 'tribute-door'},
    {id: 'applyHolyWater', label: 'Holy Water (spine)', node: 'spine'},
    {id: 'beginCrucifixHold', label: 'Hold Crucifix (spine)', node: 'spine'},
  ],
  queen: [{id: 'beginSeal', label: 'Seal Vent (mouth)', node: 'mouth'}, {id: 'cutWeb', label: 'Cut Web'}, {id: 'thawTouch', label: 'Thaw Touch'}],
  talos: [{id: 'useEmp', label: 'Use EMP'}, {id: 'beginDefuse', label: 'Defuse Core', node: 'spine'}, {id: 'strikeAnkle', label: 'Strike Ankle', node: 'tribute-door'}],
  golem: [{id: 'useMezuzah', label: 'Use Mezuzah'}, {id: 'beginWipe', label: 'Wipe Emet', node: 'mouth'}],
  drowned: [{id: 'beginSalt', label: 'Salt Line', node: 'tribute-door'}, {id: 'beginPour', label: 'Pour Water', node: 'mouth'}, {id: 'beginPlace', label: 'Place Relic', node: 'corner-b'}],
  clown: [{id: 'useFlashBulb', label: 'Flash Bulb'}, {id: 'beginClownStrike', label: 'Clown Strike', node: 'mouth'}, {id: 'dodgeThrow', label: 'Dodge Throw'}],
  werewolf: [{id: 'calmBowl', label: 'Calm Bowl'}, {id: 'beginRestraint', label: 'Restrain', node: 'mouth'}, {id: 'silverStrike', label: 'Silver Strike'}],
  cerberus: [
    {id: 'speakTrueName', label: 'True Name (spine)', node: 'spine'},
    {id: 'beginCerberusTribute', label: 'Give Tribute (tribute-door)', node: 'tribute-door'},
    {id: 'beginGatePass', label: 'Gate Pass (tribute-door)', node: 'tribute-door'},
    {id: 'beginMirrorBanish', label: 'Mirror Banish (spine)', node: 'spine'},
  ],
  fairy: [{id: 'useRowanCharm', label: 'Rowan Charm'}, {id: 'voteChangeling', label: 'Vote Glamour Decoy', node: 'corner-a'}, {id: 'speakTrueName', label: 'True Name', node: 'spine'}, {id: 'beginFairyWard', label: 'Fairy Ward'}, {id: 'beginFairyBanish', label: 'Fairy Banish'}],
  demon: [{id: 'signBargain', label: 'Sign Bargain'}, {id: 'refuseBargain', label: 'Refuse Bargain'}, {id: 'speakTrueName', label: 'True Name'}, {id: 'beginLoophole', label: 'Loophole', node: 'spine'}, {id: 'beginCircle', label: 'Draw Circle', node: 'hall'}, {id: 'beginBanish', label: 'Banish', node: 'spine'}, {id: 'raiseShield', label: 'Raise Shield'}],
  troll: [
    {id: 'answerRiddle', label: 'Answer Riddle', node: 'hall'},
    {id: 'blessStone', label: 'Bless Stone'},
    {id: 'beginTrollCircuit', label: 'Run Circuit (corner-a)', node: 'corner-a'},
    {id: 'beginTrollCrossing', label: 'Cross Bridge (tribute-door)', node: 'tribute-door'},
    {id: 'beginTrollWard', label: 'Troll Ward (spine)', node: 'spine'},
  ],
  guardian: [{id: 'beginCutWeb', label: 'Cut Web'}, {id: 'speakTrueName', label: 'True Name', node: 'spine'}, {id: 'beginWipe', label: 'Wipe Seal', node: 'mouth'}],
  flood: [{id: 'beginSeal', label: 'Seal Breach', node: 'mouth'}],
  brute: [{id: 'beginBoard', label: 'Board Door', node: 'spine'}, {id: 'beginWipe', label: 'Wipe Mark', node: 'mouth'}],
  sage: [{id: 'submitFragment', label: 'Submit Fragment'}, {id: 'placeWard', label: 'Place Ward', node: 'tribute-door'}, {id: 'beginWard', label: 'Hold Ward', node: 'spine'}, {id: 'beginBanish', label: 'Banish', node: 'mouth'}, {id: 'blessStone', label: 'Bless Stone'}],
  llorona: [{id: 'beginCircle', label: 'Salt Circle', node: 'hall'}, {id: 'presentKeepsake', label: 'Keepsake', node: 'spine'}, {id: 'speakTrueName', label: 'True Name', node: 'spine'}, {id: 'beginLight', label: 'Light Candle', node: 'spine'}],
  leviathan: [{id: 'beginSeal', label: 'Seal Hatch'}, {id: 'beginClear', label: 'Clear Drain'}],
  hunter: [{id: 'beginMirror', label: 'Hold Mirror', node: 'spine'}, {id: 'tagHunter', label: 'Tag Hunter', node: 'mouth'}, {id: 'beginThaw', label: 'Thaw'}],
  darkness: [{id: 'beginBurn', label: 'Burn Flare'}],
  pharaoh: [{id: 'beginLight', label: 'Light Brazier', node: 'hall'}, {id: 'beginBurn', label: 'Burn Scroll', node: 'mouth'}],
  mech: [{id: 'beginWatch', label: 'Watch Panel', node: 'spine'}, {id: 'beginCore', label: 'Hold Core', node: 'mouth'}, {id: 'beginDefuse', label: 'Defuse', node: 'spine'}, {id: 'sabotage', label: 'Sabotage'}],
  hanged: [{id: 'tapNoose', label: 'Tap Noose', node: 'hall-fork'}, {id: 'beginLight', label: 'Light Lantern', node: 'hall-fork'}, {id: 'beginCut', label: 'Cut Rope', node: 'hall-fork'}, {id: 'cure', label: 'Cure'}],
  kraken: [{id: 'beginLight', label: 'Light Beacon', node: 'mouth'}, {id: 'throwWater', label: 'Throw Water', node: 'mouth'}, {id: 'sabotage', label: 'Sabotage'}, {id: 'beginClear', label: 'Clear Tentacle'}],
  shoggoth: [{id: 'beginCircle', label: 'Circle', node: 'hall'}, {id: 'beginTouch', label: 'Touch Seal', node: 'hall'}, {id: 'beginYield', label: 'Yield', node: 'hall'}, {id: 'speakTrueName', label: 'True Name', node: 'spine'}, {id: 'beginMirror', label: 'Mirror', node: 'spine'}],
  camazotz: [{id: 'beginLight', label: 'Light Torch', node: 'mouth'}],
  moult: [{id: 'beginEvidence', label: 'Log Evidence'}, {id: 'voteTaken', label: 'Vote Taken'}, {id: 'beginThaw', label: 'Thaw'}, {id: 'beginTrueName', label: 'True Name', node: 'spine'}],
  'star-spawn': [{id: 'beginLamp', label: 'Hold Lamp'}, {id: 'beginCircle', label: 'Circle', node: 'hall'}, {id: 'beginMirror', label: 'Mirror', node: 'spine'}],
  lamp: [{id: 'beginOpen', label: 'Open Lamp', node: 'hall'}, {id: 'beginWish', label: 'Make Wish', node: 'spine'}, {id: 'takeOffer', label: 'Take Offer'}],
  'deep-one': [{id: 'beginCircle', label: 'Circle', node: 'hall'}, {id: 'beginLight', label: 'Light'}, {id: 'beginMirror', label: 'Mirror', node: 'spine'}],
  mimic: [{id: 'beginCall', label: 'Call Check'}, {id: 'beginCut', label: 'Cut Wire', node: 'spine'}, {id: 'beginCapture', label: 'Capture', node: 'spine'}, {id: 'beginCore', label: 'Hold Core', node: 'spine'}, {id: 'beginDefuse', label: 'Defuse', node: 'spine'}],
  spitter: [{id: 'takeBait', label: 'Take Bait'}, {id: 'dropBell', label: 'Drop Bell'}],
  'crimson-jack': [{id: 'readStone', label: 'Read Stone', node: 'hall'}, {id: 'beginDoor', label: 'Seal Door', node: 'hall-fork'}, {id: 'beginRite', label: 'Perform Rite', node: 'mouth'}],
  scarecrow: [{id: 'beginCut', label: 'Cut Knot', node: 'mouth'}, {id: 'beginPull', label: 'Pull Heart', node: 'mouth'}],
})

const SIDESTEP_WHILE_HOLDING = new Set([
  'minotaur', 'dracula', 'queen', 'talos', 'golem', 'drowned',
  'clown', 'werewolf', 'cerberus', 'fairy', 'demon', 'troll',
])

function attackRemainingMs(atk, snap) {
  if (Number.isFinite(atk?.hitInMs)) return atk.hitInMs
  if (Number.isFinite(atk?.hitAt) && Number.isFinite(snap?.at)) return atk.hitAt - snap.at
  return Infinity
}

export function extractLampSlotWords(wish) {
  if (!Array.isArray(wish?.slots)) return []
  return wish.slots.map(slot => {
    if (Array.isArray(slot)) return slot.map(String)
    if (Array.isArray(slot?.words)) return slot.words.map(String)
    if (Array.isArray(slot?.options)) return slot.options.map(String)
    return slot ? [String(slot)] : []
  })
}

export function computeSafeLampWords(wish, traps = [], chosen = null) {
  const lists = extractLampSlotWords(wish)
  const trapSets = lists.map(() => new Set())
  for (const t of Array.isArray(traps) ? traps : []) {
    const s = Number(t?.slot)
    if (Number.isInteger(s) && s >= 0 && s < trapSets.length && typeof t?.word === 'string') {
      trapSets[s].add(t.word)
    }
  }
  return lists.map((words, i) => {
    const safe = words.filter(w => !trapSets[i].has(w))
    const pool = safe.length > 0 ? safe : words
    const pick = Array.isArray(chosen) ? chosen[i] : null
    if (pick && pool.includes(pick)) return pick
    return pool[0] || ''
  })
}

export function getContextualActions(hauntType, snap, playerId = 'solo-player', uiPrefs = null) {
  if (!snap) return []
  const actions = []
  const ph = snap.haunt?.phase || snap.round?.state || 'LOBBY'
  const you = snap.you || {}
  const myNode = you.nodeId || 'hall'
  const items = Array.isArray(snap.items) ? snap.items : []
  const offerings = Array.isArray(snap.offerings) ? snap.offerings : []
  const players = Array.isArray(snap.players) ? snap.players : []
  const nodes = Array.isArray(snap.nodes) ? snap.nodes : []
  const activeHold = you.hold || you.channel || null
  const attemptId = extractAttemptId(hauntType, snap)
  const attExtra = attemptId !== null && attemptId !== undefined ? {attemptId} : {}

  // 1. Active hold: finish when ready or cancel.
  if (activeHold && typeof activeHold === 'object') {
    const fin = finishCommandForHold(hauntType, activeHold, snap)
    if (fin && isHoldReadyToFinish(hauntType, activeHold, snap, snap.at ?? 0)) {
      actions.push({id: `fin-${activeHold.id || 'hold'}`, label: `Finish ${activeHold.kind || 'Action'}`, cmd: fin, primary: true})
    }
    actions.push({
      id: `cancel-${activeHold.id || 'hold'}`,
      label: `Cancel ${activeHold.kind || 'Hold'}`,
      cmd: {type: 'cancel', ...(activeHold.id ? {channelId: activeHold.id} : {})},
    })
  }

  // 2. Incoming attack -> Sidestep ONLY inside exact engine SIDESTEP_WINDOW_MS (0..500ms); legacy haunts allow sidestep while holding
  const canDodgeNow = !activeHold || SIDESTEP_WHILE_HOLDING.has(hauntType)
  const incoming = canDodgeNow && (snap.haunt?.attacks || snap.haunt?.tells || []).find(a => {
    if (a?.targetId !== playerId) return false
    const rem = attackRemainingMs(a, snap)
    return rem >= 0 && rem <= 500
  })
  if (incoming) {
    actions.push({
      id: 'sidestep-now',
      label: 'Sidestep!',
      cmd: {type: 'sidestep', direction: 'left', ...(incoming.id ? {attackId: incoming.id} : {})},
      primary: true,
    })
  }

  // 3. Downed ally at same node -> Revive
  const downedAlly = players.find(p => p.id !== playerId && p.connected && p.downed && p.nodeId === myNode)
  if (downedAlly) {
    actions.push({id: `revive-${downedAlly.id}`, label: `Revive ${downedAlly.name || downedAlly.id}`, cmd: {type: 'revive', targetId: downedAlly.id}})
  }

  // 4. Breather phase
  if (ph === 'BREATHER_1' || ph === 'BREATHER_2') {
    actions.push({id: 'skip-breather', label: 'Skip Breather', cmd: {type: 'skipBreather'}, primary: true})
    return actions
  }

  // 5. PREP phase: pick up offerings / items & start
  if (ph === 'PREP') {
    for (const off of offerings.filter(o => o.state === 'STAGED' && o.nodeId === myNode).slice(0, 2)) {
      actions.push({id: `pick-off-${off.id}`, label: `Pick Up ${off.label || off.id}`, cmd: {type: 'pickup', offeringId: off.id}, primary: true})
    }
    for (const it of items.filter(i => i.state === 'STAGED' && i.nodeId === myNode).slice(0, 2)) {
      actions.push({id: `pick-it-${it.id}`, label: `Pick Up ${it.label || it.id}`, cmd: {type: 'pickupItem', itemId: it.id}, primary: true})
    }
    if (actions.length === 0) {
      const nextStaged = offerings.find(o => o.state === 'STAGED' && o.nodeId) || items.find(i => i.state === 'STAGED' && i.nodeId)
      if (nextStaged) {
        const path = bfsPath(nodes, myNode, nextStaged.nodeId, snap.haunt?.blockedEdges)
        const nextHop = path[0] || nextStaged.nodeId
        actions.push({id: `walk-${nextHop}`, label: `Move -> ${nextHop}`, cmd: {type: 'move', toNodeId: nextHop}, targetNodeId: nextStaged.nodeId})
      }
    }
    actions.push({id: 'start-r1', label: 'Start Round 1', cmd: {type: 'start'}, primary: true})
    return actions
  }

  // 6. Active play rounds (R1/R2/R3)
  if (ph === 'R1' || ph === 'R2' || ph === 'R3') {
    // Minotaur offerings & delivery (skip deliver button while already channelling delivery)
    if (you.carryingOfferingId) {
      if (myNode === 'tribute-door') {
        if (!activeHold) actions.push({id: 'deliver-off', label: 'Deliver Offering (tribute-door)', cmd: {type: 'deliver', offeringId: you.carryingOfferingId}, primary: true})
      } else {
        const step = bfsPath(nodes, myNode, 'tribute-door', snap.haunt?.blockedEdges)[0]
        if (step) actions.push({id: 'to-door', label: `Walk -> ${step} (Tribute)`, cmd: {type: 'move', toNodeId: step}})
      }
    } else {
      for (const off of offerings.filter(o => o.state === 'STAGED' && o.nodeId === myNode).slice(0, 1)) {
        actions.push({id: `pick-off-${off.id}`, label: `Pick Up ${off.label || off.id}`, cmd: {type: 'pickup', offeringId: off.id}})
      }
    }

    // Staged items at this node (supports both legacy items[] and string-or-object nearbyItems[])
    const nearby = Array.isArray(you.nearbyItems) ? you.nearbyItems : []
    const normNearby = nearby.map(it => typeof it === 'string' ? {id: it, label: it} : it).filter(it => it?.id)
    const invIds = Array.isArray(you.inventory) ? you.inventory.map(it => it?.id || it).filter(Boolean) : []
    const seenPick = new Set()
    for (const it of [...items.filter(i => i.state === 'STAGED' && i.nodeId === myNode), ...normNearby]) {
      if (!it?.id || seenPick.has(it.id)) continue
      if (hauntType === 'drowned' && it.id === 'drowned-relic' && !(snap.haunt?.flood?.salted && snap.haunt?.flood?.poured)) continue
      seenPick.add(it.id)
      actions.push({id: `pick-it-${it.id}`, label: `Pick ${it.label || it.id}`, cmd: {type: 'pickupItem', itemId: it.id}})
      if (seenPick.size >= 4) break
    }
    if (seenPick.size > 0 && invIds.length >= 2) {
      // Offer dropping any carried item when inventory is full so players choose which slot to free
      for (const dropId of invIds) {
        actions.push({id: `drop-${dropId}`, label: `Drop ${dropId}`, cmd: {type: 'dropItem', itemId: dropId}})
      }
    }

    // Strike every live non-stunned enemy in strikeTargets or at the player's node
    const targets = snap.haunt?.strikeTargets || you.strikeTargets || []
    const liveList = (snap.haunt?.enemies || snap.haunt?.creatures || [])
      .filter(e => e && e.alive !== false && (e.hp === undefined || e.hp > 0) && !(Number(e.stunnedMs || 0) > 0))
    const stunnedSet = new Set((snap.haunt?.enemies || snap.haunt?.creatures || [])
      .filter(e => Number(e?.stunnedMs || 0) > 0).map(e => e.id))
    const localEnemies = liveList.filter(e => e.nodeId === myNode).map(e => e.id)
    const seenTgt = new Set()
    for (const tid of [...targets, ...localEnemies]) {
      if (!tid || seenTgt.has(tid) || stunnedSet.has(tid)) continue
      seenTgt.add(tid)
      actions.push({id: `strike-${tid}`, label: `Strike ${tid}`, cmd: {type: 'strike', targetId: tid}, primary: seenTgt.size === 1})
    }
    const bossHit = BOSS_HIT_BY_HAUNT[hauntType]
    if (bossHit && (ph === 'R2' || ph === 'R3')) {
      actions.push({
        id: `boss-${bossHit}`,
        label: bossHit.replace(/^hit/, 'Hit '),
        cmd: {
          type: bossHit,
          targetId: 'boss',
          ...(hauntType === 'minotaur' ? {amount: 50} : {}),
          ...(hauntType === 'werewolf' ? {silver: true} : {}),
          ...(hauntType === 'fairy' ? {coldIron: true} : {}),
        },
      })
    }

    const addRite = (id, label, cmd, primary = false) => actions.push({id, label, cmd, ...(primary ? {primary: true} : {})})
    const h = snap.haunt || {}

    // Minotaur thread flow in R3
    if (hauntType === 'minotaur') {
      const th = h.thread || snap.thread || {}
      if (ph === 'R3' && !th.laid) {
        if (th.carriedBy === playerId) {
          addRite('mino-lay-thread', `Lay Thread (${th.exitNodeId || 'hall'})`, {type: 'layThread'}, myNode === (th.exitNodeId || 'hall'))
        } else if (!th.carriedBy) {
          addRite('mino-pick-thread', `Pick Thread (${th.nodeId || 'corner-a'})`, {type: 'pickThread'}, myNode === (th.nodeId || 'corner-a'))
        }
      }
      return actions
    }

    // Hanged solo free-hand flow while holding light (at hall-fork); exact key is rit.noose.lowered
    if (hauntType === 'hanged') {
      const rit = h.ritual || {}
      const nNode = rit.noose?.nodeId || rit.nooseNodeId || 'hall-fork'
      const lowered = rit.noose ? Boolean(rit.noose.lowered) : (rit.lowered !== false)
      if (rit.armedBy === playerId && !rit.cutLive) {
        addRite('hanged-cut', `Cut Rope (${nNode})`, {type: 'beginCut', nodeId: nNode, ...attExtra}, true)
      } else if (!rit.armedBy && !rit.cutLive && (ph === 'R3' ? lowered : true)) {
        addRite('hanged-tap', `Tap Noose (${nNode})`, {type: 'tapNoose', nodeId: nNode, ...attExtra}, Boolean(activeHold))
      }
      if (!activeHold && (ph === 'R3' ? lowered : true)) {
        addRite('hanged-light', `Light Lantern (${nNode})`, {type: 'beginLight', nodeId: nNode, ...attExtra})
      }
      for (const pl of players.filter(p => p.id !== playerId && rit.possessedId === p.id)) {
        addRite(`hanged-cure-${pl.id}`, `Cure ${pl.name || pl.id}`, {type: 'cure', targetId: pl.id, nodeId: pl.nodeId, ...attExtra})
      }
      return actions
    }

    // Deep One / Star Spawn (gate Star Spawn lamp buttons on sky open; R3 uses !l.lit and relights lowest-burn lamp during holdout)
    if (hauntType === 'deep-one' || hauntType === 'star-spawn') {
      const cards = h.cards || h.ritual?.cards || []
      const struck = new Set((h.ritual?.struck || []).map(x => typeof x === 'string' ? x : x?.cardId).filter(Boolean))
      const unStruckCards = cards.filter(card => {
        const cid = typeof card === 'string' ? card : card?.id
        return cid && !card?.struck && !struck.has(cid)
      })
      const aligns = Number(h.ritual?.alignments ?? h.ritual?.align ?? 0)
      const alignTarget = Number(h.ritual?.alignmentTarget ?? 3)
      if (hauntType === 'star-spawn') {
        const lamps = Array.isArray(h.lamps) ? h.lamps : []
        let targetLamp = ph === 'R2'
          ? (lamps.find(l => !l.litOnce) || lamps.find(l => !l.lit) || null)
          : (lamps.find(l => !l.lit) || null)
        if (!targetLamp && ph === 'R3' && aligns >= alignTarget && unStruckCards.length > 1) {
          const low = lamps
            .filter(l => Number.isFinite(l?.burnRemainingMs) && l.burnRemainingMs < 14000)
            .sort((a, b) => a.burnRemainingMs - b.burnRemainingMs)[0]
          if (low) targetLamp = low
        }
        const lampNode = targetLamp?.nodeId || 'corner-a'
        if ((ph === 'R2' || ph === 'R3') && (!h.sky || h.sky.state === 'open') && targetLamp) {
          addRite('star-lamp', `Hold Lamp (${lampNode})`, {type: 'beginLamp', nodeId: lampNode, ...attExtra}, myNode === lampNode)
        }
      }
      if (players.length > 1) {
        addRite(`${hauntType}-circle`, 'Circle (hall)', {type: 'beginCircle', nodeId: 'hall', ...attExtra})
      }
      if (hauntType === 'deep-one' && h.ritual?.surfaced && h.ritual?.poolNodeId) {
        const lightNode = h.ritual.poolNodeId
        addRite('deep-one-light', `Light (${lightNode})`, {type: 'beginLight', nodeId: lightNode, ...attExtra}, true)
      }
      if (ph === 'R3') {
        const starReady = hauntType !== 'star-spawn' || (aligns >= alignTarget && unStruckCards.length <= 1) || (h.ritual?.step === 'mirror')
        if (starReady) {
          const knownGlyphs = Array.isArray(you.glyphs) ? you.glyphs : []
          for (const card of unStruckCards) {
            const cid = typeof card === 'string' ? card : card?.id
            if (hauntType === 'deep-one' && knownGlyphs.length > 0 && Array.isArray(card?.glyphs)) {
              const matches = knownGlyphs.every((gl, gi) => card.glyphs[gi] === gl)
              if (!matches) continue
            }
            const label = typeof card === 'object' && card?.name
              ? `Mirror: ${card.name} (spine)`
              : (Array.isArray(card?.glyphs) ? `Mirror: ${cid} [${card.glyphs.join('/')}] (spine)` : `Mirror: ${cid} (spine)`)
            addRite(`mirror-${cid}`, label, {type: 'beginMirror', cardId: cid, nodeId: 'spine', ...attExtra}, hauntType === 'deep-one' ? knownGlyphs.length === 3 : true)
          }
        }
      }
      return actions
    }

    // Crimson Jack: solo stones at corner-a/spine/corner-b, clue-filtered spots/facings, gifts at hall, door at hall-fork
    if (hauntType === 'crimson-jack') {
      const litStones = (h.stones || []).filter(s => s.lit)
      if (litStones.length > 0) {
        for (const s of litStones) {
          addRite(`jack-stone-${s.nodeId}`, `Read Stone (${s.nodeId}: ${s.category})`, {type: 'readStone', nodeId: s.nodeId, ...attExtra}, myNode === s.nodeId)
        }
      } else if (ph === 'R3') {
        addRite('jack-stone', 'Read Stone (corner-a)', {type: 'readStone', nodeId: 'corner-a', ...attExtra})
      }
      if (ph === 'R3' && snap.jack?.risen && !snap.jack?.down && !snap.jack?.braced) {
        const jNode = snap.jack.nodeId || 'mouth'
        addRite('jack-strike-boss', `Strike Jack (${jNode})`, {type: 'strike', targetId: 'jack'}, myNode === jNode)
      }
      const needBar = ph === 'R3' && (!h.door?.barred || Number(h.door?.barRemainingMs || 0) < 8000)
      addRite('jack-door', 'Seal Door (hall-fork)', {type: 'beginDoor', nodeId: h.door?.nodeId || 'hall-fork', ...attExtra}, needBar)
      const clues = Array.isArray(you.clues) ? you.clues : []
      const badSpots = new Set(clues.filter(c => c.category === 'spot').map(c => c.value || c.not || c.eliminated).filter(Boolean))
      const badFacings = new Set(clues.filter(c => c.category === 'facing').map(c => c.value || c.not || c.eliminated).filter(Boolean))
      const allSpots = Array.isArray(h.rite?.spots) && h.rite.spots.length ? h.rite.spots : ['mouth']
      const allFacings = Array.isArray(h.rite?.facings) && h.rite.facings.length ? h.rite.facings : ['hearth', 'door', 'window', 'stair']
      const spots = allSpots.filter(s => !badSpots.has(s))
      const facings = allFacings.filter(f => !badFacings.has(f))
      const showSpots = spots.length ? spots : allSpots
      const showFacings = facings.length ? facings : allFacings
      for (const spot of showSpots) {
        for (const facing of showFacings) {
          addRite(`jack-rite-${spot}-${facing}`, `Rite ${facing} (${spot})`, {type: 'beginRite', facing, nodeId: spot, ...attExtra}, showSpots.length === 1 && showFacings.length === 1 && Boolean(snap.jack?.down) && Boolean(h.door?.barred))
        }
      }
      return actions
    }

    // Lamp: surface/read trap pages, cycle per-slot words, and compute trap-free wish sentence
    if (hauntType === 'lamp') {
      const wish = h.wish || {}
      const lampNode = wish.lampNodeId || 'hall'
      const deskNode = wish.deskNodeId || 'spine'
      if (players.length > 1) {
        addRite('lamp-open', `Open Lamp (${lampNode})`, {type: 'beginOpen', nodeId: lampNode, ...attExtra})
      }
      if (Array.isArray(wish.pages)) {
        const readyPage = wish.pages.find(pg => !pg.read && pg.surfacesInMs <= 0)
        if (readyPage && readyPage.nodeId !== myNode) {
          const hop = bfsPath(nodes, myNode, readyPage.nodeId, snap.haunt?.blockedEdges)[0]
          if (hop) addRite(`lamp-page-${readyPage.page}`, `Read Page ${readyPage.page} -> ${hop}`, {type: 'move', toNodeId: hop}, true)
        }
      }
      const lists = extractLampSlotWords(wish)
      if (lists.length > 0) {
        const traps = Array.isArray(you.notebook?.traps) ? you.notebook.traps : []
        const safeWords = computeSafeLampWords(wish, traps, uiPrefs?.lampWords)
        for (let i = 0; i < lists.length; i++) {
          if (lists[i].length > 1) {
            addRite(`lamp-slot-${i}`, `Word ${i + 1}: ${safeWords[i]}`, {type: '__uiLampCycle', slot: i})
          }
        }
        if (wish.practice || !Array.isArray(wish.endings) || wish.endings.length === 0) {
          addRite('lamp-wish-practice', `Practice Wish (${deskNode})`, {type: 'beginWish', words: safeWords, ending: null, nodeId: deskNode, ...attExtra}, true)
        } else {
          for (const end of wish.endings) {
            const eid = typeof end === 'string' ? end : end?.id
            if (!eid) continue
            addRite(`lamp-wish-${eid}`, `Wish ${typeof end === 'object' && end?.label ? end.label : eid} (${deskNode})`, {type: 'beginWish', words: safeWords, ending: eid, nodeId: deskNode, ...attExtra})
          }
        }
      }
      const offer = wish.offer || h.offer
      if (offer?.id) addRite(`lamp-offer-${offer.id}`, 'Take Offer', {type: 'takeOffer', offerId: offer.id})
      return actions
    }

    // Sage: 1-indexed fragmentIndex (1..3) at FRAGMENT_NODES = ['hall', 'corner-a', 'corner-b'] + required ward placements (tribute-door, spine)
    if (hauntType === 'sage') {
      const prefix = Number(h.name?.progress ?? h.name?.prefix ?? 0)
      const nameDone = Boolean(h.name?.complete) || prefix >= 3
      if (!nameDone && (ph === 'R2' || ph === 'R3')) {
        for (let i = 1; i <= 3; i++) {
          if (i <= prefix) continue
          const fNode = h.name?.nodes?.[i - 1] || h.name?.fragmentNodes?.[i - 1] || SAGE_FRAGMENT_NODES[i - 1]
          addRite(`sage-frag-${i}`, `Submit Frag ${i} (${fNode})`, {type: 'submitFragment', fragmentIndex: i, nodeId: fNode, ...attExtra}, i === prefix + 1 && myNode === fNode)
        }
      }
      const reqPlaces = Array.isArray(h.placements?.required) ? h.placements.required : ['tribute-door', 'spine']
      const donePlaces = new Set(Array.isArray(h.placements?.placed) ? h.placements.placed : [])
      for (const pNode of reqPlaces) {
        if (!donePlaces.has(pNode)) {
          addRite(`sage-place-${pNode}`, `Place Ward (${pNode})`, {type: 'placeWard', nodeId: pNode, ...attExtra}, myNode === pNode)
        }
      }
      const wardMirror = h.wards?.mirror?.nodeId || 'spine'
      if (ph === 'R3') {
        addRite('sage-ward', `Hold Ward (${wardMirror})`, {type: 'beginWard', nodeId: wardMirror, ...attExtra})
        if (nameDone) addRite('sage-banish', 'Banish (mouth)', {type: 'beginBanish', nodeId: 'mouth', ...attExtra}, myNode === 'mouth')
      }
      for (const sid of h.stoned || []) {
        const tid = typeof sid === 'string' ? sid : sid?.id || sid?.playerId
        if (tid) addRite(`sage-bless-${tid}`, `Bless ${tid}`, {type: 'blessStone', targetId: tid})
      }
      return actions
    }

    // Troll: riddle parts use status: 'OPEN' | 'SOLVED' | 'LOCKED'
    if (hauntType === 'troll') {
      const riddle = h.troll?.riddle || h.riddle || null
      const partObj = Array.isArray(riddle?.parts)
        ? (riddle.parts.find(pt => pt.status === 'OPEN') || riddle.parts.find(pt => pt.status !== 'SOLVED'))
        : riddle
      if (partObj && partObj.status !== 'SOLVED') {
        const partNum = partObj.part || riddle?.currentPart || riddle?.part || 1
        const opts = partObj.options || riddle?.options || []
        opts.forEach((opt, idx) => {
          const lbl = typeof opt === 'string' ? opt : opt?.label || `Option ${idx + 1}`
          addRite(`troll-riddle-${partNum}-${idx}`, `Riddle P${partNum}: ${lbl} (hall)`, {type: 'answerRiddle', part: partNum, choice: idx})
        })
      }
      for (const pl of players.filter(p => p.stoned || (h.stoned || []).includes(p.id))) {
        addRite(`troll-bless-${pl.id}`, `Bless ${pl.name || pl.id}`, {type: 'blessStone', targetId: pl.id})
      }
      addRite('troll-circuit', 'Run Circuit (corner-a)', {type: 'beginTrollCircuit', nodeId: 'corner-a'})
      addRite('troll-cross', 'Cross Bridge (tribute-door)', {type: 'beginTrollCrossing', nodeId: 'tribute-door'})
      addRite('troll-ward', 'Troll Ward (spine)', {type: 'beginTrollWard', nodeId: 'spine'})
      return actions
    }

    // Fairy: expose glamour-decoy vote target at DECOY_NODE ('corner-a'); check trueNameSpoken; exact WARD='spine', BANISH='mouth'
    if (hauntType === 'fairy') {
      const decoyNode = h.boss?.decoyNodeId || h.decoyNodeId || 'corner-a'
      addRite('fairy-rowan', 'Rowan Charm', {type: 'useRowanCharm', nodeId: myNode})
      if (ph === 'R3') {
        if (!h.boss?.changelingExposed) {
          addRite('fairy-vote-decoy', `Vote Glamour Decoy (${decoyNode})`, {type: 'voteChangeling', targetId: 'glamour-decoy'}, myNode === decoyNode)
          for (const pl of players) {
            addRite(`fairy-vote-${pl.id}`, `Vote ${pl.name || pl.id}`, {type: 'voteChangeling', targetId: pl.id})
          }
        }
        if (!h.boss?.trueNameSpoken) {
          addRite('fairy-name', 'True Name (spine)', {type: 'speakTrueName', nodeId: 'spine'}, myNode === 'spine')
        }
        addRite('fairy-ward', 'Fairy Ward (spine)', {type: 'beginFairyWard', nodeId: 'spine'})
        addRite('fairy-banish', 'Fairy Banish (mouth)', {type: 'beginFairyBanish', nodeId: 'mouth'}, Boolean(h.boss?.changelingExposed && h.boss?.trueNameSpoken))
      }
      return actions
    }

    // Guardian: explicit webId + strike 'talos' + wipe at mouth + true name at spine (check h.nameSpoken)
    if (hauntType === 'guardian') {
      const intactWebs = (h.webs || []).filter(w => w.state === 'intact')
      for (const w of intactWebs) {
        addRite(`guard-web-${w.id}`, `Cut ${w.id} (${w.nodeId})`, {type: 'beginCutWeb', webId: w.id, nodeId: w.nodeId}, w.nodeId === myNode)
      }
      if (ph === 'R3' && h.boss?.present && h.boss?.state !== 'DOWN' && h.boss?.state !== 'SUPPRESSED' && !Number(h.boss?.suppressionRemainingMs || 0)) {
        addRite('guard-strike-boss', `Strike talos (${h.boss.nodeId || 'mouth'})`, {type: 'strike', targetId: 'talos'}, false)
      }
      if (!h.nameSpoken) addRite('guard-name', 'True Name (spine)', {type: 'speakTrueName', nodeId: 'spine'})
      addRite('guard-wipe', `Wipe Seal (${h.wipe?.nodeId || 'mouth'})`, {type: 'beginWipe', nodeId: h.wipe?.nodeId || 'mouth'})
      return actions
    }

    // Demon: omit itemId on loophole so engine selects carried item cleanly
    if (hauntType === 'demon') {
      const offer = h.demon?.offer || h.offer
      if (offer?.id) {
        addRite(`demon-sign-${offer.id}`, 'Sign Bargain', {type: 'signBargain', offerId: offer.id})
        addRite(`demon-refuse-${offer.id}`, 'Refuse Bargain', {type: 'refuseBargain', offerId: offer.id})
      }
      addRite('demon-name', 'True Name', {type: 'speakTrueName'})
      addRite('demon-loop', 'Loophole (spine)', {type: 'beginLoophole', nodeId: h.demon?.loopholeNodeId || 'spine'})
      addRite('demon-circle', 'Draw Circle (hall)', {type: 'beginCircle', nodeId: h.demon?.circleNodeId || 'hall'})
      addRite('demon-banish', 'Banish (spine)', {type: 'beginBanish', nodeId: h.demon?.banishNodeId || 'spine'})
      addRite('demon-shield', 'Raise Shield', {type: 'raiseShield'})
      return actions
    }

    // Mech: exact WATCH_NODE=spine, CORE_NODE=mouth, ANCHOR_NODE=spine
    if (hauntType === 'mech') {
      const others = players.filter(p => p.id !== playerId && p.connected && !p.downed)
      const watchNode = h.watch?.nodeId || 'spine'
      const coreNode = h.core?.nodeId || 'mouth'
      const defuseNode = h.defuse?.nodeId || 'spine'
      for (const oth of others) {
        addRite(`mech-watch-${oth.id}`, `Watch ${oth.name || oth.id} (${watchNode})`, {type: 'beginWatch', targetId: oth.id, nodeId: watchNode})
      }
      addRite('mech-core', `Hold Core (${coreNode})`, {type: 'beginCore', nodeId: coreNode})
      addRite('mech-defuse', `Defuse (${defuseNode})`, {type: 'beginDefuse', nodeId: defuseNode, ...(others[0] ? {watchTargetId: others[0].id} : {})})
      if (you.role === 'traitor') {
        addRite('mech-sab-core', 'Sabotage Core', {type: 'sabotage', kind: 'core'})
        addRite('mech-sab-anchor', 'Sabotage Anchor', {type: 'sabotage', kind: 'anchor'})
      }
      return actions
    }

    // Hunter: MIRROR_NODE=spine, TAG_NODE=mouth (show Strike hunter in R3 when unpinned!)
    if (hauntType === 'hunter') {
      const mNode = h.mirror?.nodeId || 'spine'
      addRite('hunter-mirror', `Hold Mirror (${mNode})`, {type: 'beginMirror', nodeId: mNode})
      if (ph === 'R3' && h.hunter?.present && !h.hunter?.pinned) {
        addRite('hunter-strike-boss', `Strike hunter (${h.hunter.nodeId || 'mouth'})`, {type: 'strike', targetId: 'hunter'}, myNode === (h.hunter.nodeId || 'mouth'))
      }
      const revealId = h.hunter?.revealId || h.mirror?.revealId
      const tNode = h.tag?.nodeId || 'mouth'
      if (revealId) addRite('hunter-tag', `Tag Hunter (${tNode})`, {type: 'tagHunter', revealId, nodeId: tNode}, true)
      for (const pl of players.filter(p => p.frozen?.freezeId || p.frozen?.id)) {
        const fid = pl.frozen.freezeId || pl.frozen.id
        addRite(`hunter-thaw-${pl.id}`, `Thaw ${pl.name || pl.id}`, {type: 'beginThaw', targetId: pl.id, freezeId: fid, nodeId: pl.nodeId})
      }
      return actions
    }

    // Moult: staged evidence pieces at exact nodes (hall, corner-a, corner-b), voteTaken, thaw, strike boss, trueName
    if (hauntType === 'moult') {
      const stagedPieces = (h.evidence?.pieces || []).filter(pc => pc.state === 'STAGED')
      for (const pc of stagedPieces) {
        addRite(`moult-ev-${pc.id}`, `Log ${pc.id} (${pc.nodeId})`, {type: 'beginEvidence', nodeId: pc.nodeId, ...attExtra}, myNode === pc.nodeId)
      }
      if (h.vote?.open) {
        for (const eid of h.vote?.eligible || players.map(p => p.id)) {
          addRite(`moult-vote-${eid}`, `Vote ${eid}`, {type: 'voteTaken', targetId: eid, ...attExtra})
        }
      }
      for (const fr of h.frozen || []) {
        const tid = typeof fr === 'string' ? fr : fr?.playerId || fr?.id
        const fid = typeof fr === 'object' ? fr?.freezeId || fr?.id : null
        if (tid) addRite(`moult-thaw-${tid}`, `Thaw ${tid}`, {type: 'beginThaw', targetId: tid, ...(fid ? {freezeId: fid} : {}), ...attExtra})
      }
      const beast = snap.beast || h.beast || h.boss || {}
      if (ph === 'R3' && !beast.suppressed && !Number(beast.suppressedRemainingMs || beast.suppressionRemainingMs || 0)) {
        const bNode = beast.nodeId || 'mouth'
        addRite('moult-strike-boss', `Strike beast (${bNode})`, {type: 'strike', targetId: 'beast'}, myNode === bNode)
      }
      if (ph === 'R2' || ph === 'R3') {
        const readyName = Boolean(beast.suppressed && (h.evidence?.collected ?? 0) >= (h.evidence?.required ?? 3))
        addRite('moult-name', 'True Name (spine)', {type: 'beginTrueName', nodeId: 'spine', ...attExtra}, readyName)
      }
      return actions
    }

    // Leviathan: beginClear MUST send the denied node (never blindly player's own node)
    if (hauntType === 'leviathan') {
      const unsealed = (h.anchors || []).find(a => a.active && !a.sealed && !a.denied)
      const sealNode = unsealed?.nodeId || myNode
      addRite('lev-seal', `Seal Hatch (${sealNode})`, {type: 'beginSeal', nodeId: sealNode})
      const denied = (h.anchors || []).find(a => a.denied)?.nodeId || h.deniedNode || null
      if (denied) {
        addRite('lev-clear', `Clear Drain (${denied})`, {type: 'beginClear', nodeId: denied}, true)
      }
      return actions
    }

    // Darkness: offer all unburned anchors, prioritizing partially burned (stage > 0) not on Darkness, then farthest (R2/R3 only)
    if (hauntType === 'darkness') {
      if (ph === 'R2' || ph === 'R3') {
        const darkNode = h.darkness?.nodeId || null
        const distFromDark = a => darkNode
          ? (a.nodeId === darkNode ? 0 : bfsPath(nodes, darkNode, a.nodeId, snap.haunt?.blockedEdges).length)
          : 0
        const unburned = (h.anchors || []).filter(a => !a.burned)
          .slice()
          .sort((a, b) =>
            (Number(b.nodeId !== darkNode) - Number(a.nodeId !== darkNode))
            || ((b.stage || 0) - (a.stage || 0))
            || (distFromDark(b) - distFromDark(a))
          )
        for (let idx = 0; idx < Math.min(5, unburned.length); idx++) {
          const a = unburned[idx]
          addRite(`dark-burn-${a.nodeId}`, `Burn Flare (${a.nodeId})`, {type: 'beginBurn', nodeId: a.nodeId}, idx === 0)
        }
      }
      return actions
    }

    // Kraken: omit itemId on throwWater; beginClear sends exact deniedNode ('hall-fork')
    if (hauntType === 'kraken') {
      const wNode = h.window?.nodeId || 'mouth'
      addRite('krak-light', `Light Beacon (${wNode})`, {type: 'beginLight', nodeId: wNode})
      addRite('krak-water', `Throw Water (${wNode})`, {type: 'throwWater', targetId: 'kraken', nodeId: wNode})
      const denied = h.deniedNode || (h.crush?.state === 'denied' ? h.crush?.nodeId : null)
      if (denied) {
        addRite('krak-clear', `Clear Tentacle (${denied})`, {type: 'beginClear', nodeId: denied}, true)
      }
      if (you.role === 'traitor') addRite('krak-sab', 'Sabotage', {type: 'sabotage'})
      return actions
    }

    // Shoggoth: never emit bare finishCure without channelId (handled in step 1 while holding)
    if (hauntType === 'shoggoth') {
      const rit = h.ritual || {}
      const cNode = rit.circle?.nodeId || 'hall'
      const cureNode = rit.cure?.nodeId || 'hall'
      const mNode = rit.mirrorNodeId || 'spine'
      if (rit.stage === 'circle' || !rit.stage) {
        addRite('shog-circle', `Circle (${cNode})`, {type: 'beginCircle', nodeId: cNode, ...attExtra}, myNode === cNode)
      }
      if (rit.stage === 'possession') {
        if (rit.chosenId === playerId) {
          addRite('shog-yield', `Yield (${cureNode})`, {type: 'beginYield', nodeId: cureNode, ...attExtra}, myNode === cureNode)
        } else {
          addRite('shog-touch', `Touch Seal (${cureNode})`, {type: 'beginTouch', nodeId: cureNode, ...attExtra}, myNode === cureNode)
        }
      }
      if (rit.stage === 'banish') {
        addRite('shog-name', `True Name (${mNode})`, {type: 'speakTrueName', nodeId: mNode, ...attExtra}, myNode === mNode)
        addRite('shog-mirror', `Mirror (${mNode})`, {type: 'beginMirror', nodeId: mNode, ...attExtra}, myNode === mNode)
      }
      return actions
    }

    // Spitter: offer dropBell (solo) / ringBell (party) ONLY when standing on a clean room, targeting non-spitter node (prefer fouled!)
    if (hauntType === 'spitter') {
      const spitterNode = h.spitter?.nodeId || null
      const fouledSet = new Set(Array.isArray(h.puddles) ? h.puddles.map(p => p.nodeId || p) : Object.keys(h.puddles || {}))
      const isSolo = players.length <= 1
      const cmdType = isSolo ? 'dropBell' : 'ringBell'
      const labelWord = isSolo ? 'Drop Bell' : 'Ring Bell'
      if (!fouledSet.has(myNode)) {
        if (!h.spit) {
          addRite('spit-bait', `Take Bait (${myNode})`, {type: 'takeBait'})
        }
        if (!h.bell && !(Number(h.bellReadyInMs || 0) > 0)) {
          const meNodeObj = nodes.find(n => n.id === myNode)
          const candidates = [myNode, ...(meNodeObj?.connections || [])]
            .filter((nid, idx, arr) => nid && arr.indexOf(nid) === idx && nodes.some(n => n.id === nid && !n.forbidden) && nid !== spitterNode)
          candidates.sort((a, b) => Number(fouledSet.has(b)) - Number(fouledSet.has(a)))
          for (const nid of candidates) {
            addRite(`spit-bell-${nid}`, `${labelWord} (${nid})`, {type: cmdType, nodeId: nid}, fouledSet.has(nid))
          }
        }
      }
      return actions
    }

    // Mimic: CALL_ROOMS excluding android's current room, vs VENT_NODE ('spine') for cut/capture/core/defuse
    if (hauntType === 'mimic') {
      const calls = h.calls || {}
      const ventNode = calls.ventNodeId || 'spine'
      const androidNode = h.android?.nodeId || null
      const nextCall = calls.next || 1
      const used = calls.usedRooms || []
      const secondPool = (calls.secondRooms || ['corner-b', 'hall-fork', 'tribute-door']).filter(r => r !== androidNode)
      const callPool = (calls.callRooms || ['corner-a', 'corner-b', 'hall', 'hall-fork', 'mouth', 'tribute-door']).filter(r => r !== androidNode)
      const callNode = nextCall === 2
        ? (secondPool[0] || callPool[0] || 'corner-b')
        : (callPool.find(r => !used.includes(r)) || callPool[0] || 'hall')
      addRite('mimic-call', `Call Check (${callNode})`, {type: 'beginCall', nodeId: callNode, ...attExtra})
      addRite('mimic-cut', `Cut Wire (${ventNode})`, {type: 'beginCut', nodeId: ventNode, ...attExtra})
      addRite('mimic-capture', `Capture (${ventNode})`, {type: 'beginCapture', nodeId: ventNode, ...attExtra})
      addRite('mimic-core', `Hold Core (${ventNode})`, {type: 'beginCore', nodeId: ventNode, ...attExtra})
      addRite('mimic-defuse', `Defuse (${ventNode})`, {type: 'beginDefuse', nodeId: ventNode, ...attExtra})
      return actions
    }

    // Pharaoh: beginLight REQUIRES carried torch itemId from you.torches; offer Strike pharaoh in R3 to stagger
    if (hauntType === 'pharaoh') {
      const torches = Array.isArray(you.torches) ? you.torches : []
      const unlit = torches.find(t => !t.lit)
      const lit = torches.find(t => t.lit)
      const bNode = h.brazierNode || 'hall'
      const pNode = h.boss?.nodeId || h.pharaohNode || 'mouth'
      if (ph === 'R3' && h.boss?.present && h.boss?.state !== 'STAGGERED' && !Number(h.boss?.suppressionRemainingMs || 0)) {
        addRite('pharaoh-strike-boss', `Strike pharaoh (${pNode})`, {type: 'strike', targetId: 'pharaoh'}, myNode === pNode)
      }
      if (unlit?.itemId) {
        addRite('pharaoh-light', `Light Torch (${bNode})`, {type: 'beginLight', itemId: unlit.itemId, nodeId: bNode}, myNode === bNode)
      }
      if (lit?.itemId) {
        addRite('pharaoh-burn', `Burn Pharaoh (${pNode})`, {type: 'beginBurn', itemId: lit.itemId, nodeId: pNode}, myNode === pNode && h.boss?.state === 'STAGGERED')
      }
      return actions
    }

    // Llorona: solo skips circle (NOT_REQUIRED); keepsake at corner-a -> present/trueName/light at spine
    if (hauntType === 'llorona') {
      if (players.length > 1) {
        addRite('llorona-circle', 'Salt Circle (hall)', {type: 'beginCircle', nodeId: 'hall', ...attExtra})
      }
      addRite('llorona-keepsake', 'Keepsake (spine)', {type: 'presentKeepsake', nodeId: 'spine', ...attExtra})
      addRite('llorona-name', 'True Name (spine)', {type: 'speakTrueName', nodeId: 'spine', ...attExtra})
      addRite('llorona-light', 'Light Candle (spine)', {type: 'beginLight', nodeId: 'spine', ...attExtra})
      return actions
    }

    // Dracula: exact WARD_NODES=['tribute-door','hall-fork'] using h.wards.placedNodes + MIRROR_NODE='spine'
    if (hauntType === 'dracula') {
      const placed = new Set(Array.isArray(h.wards?.placedNodes) ? h.wards.placedNodes : (Array.isArray(h.wards?.placed) ? h.wards.placed : []))
      for (const wn of ['tribute-door', 'hall-fork']) {
        if (!placed.has(wn)) addRite(`drac-garlic-${wn}`, `Place Garlic (${wn})`, {type: 'placeGarlic', wardNodeId: wn}, myNode === wn)
      }
      if (ph === 'R3') {
        addRite('drac-water', 'Holy Water (spine)', {type: 'applyHolyWater', nodeId: 'spine'})
        addRite('drac-crux', 'Hold Crucifix (spine)', {type: 'beginCrucifixHold', nodeId: 'spine'})
      }
      return actions
    }

    // Scarecrow: use live h.scarecrow.nodeId (scarecrow moves along mouth -> spine -> hall-fork -> hall)
    if (hauntType === 'scarecrow') {
      if (ph === 'R2' || ph === 'R3') {
        const scNode = h.scarecrow?.nodeId || 'mouth'
        const knots = Number(h.scarecrow?.knots ?? 0)
        const need = Number(h.scarecrow?.knotsNeeded ?? 3)
        if (ph === 'R3' && knots >= need) {
          addRite('scarecrow-pull', `Pull Heart (${scNode})`, {type: 'beginPull', nodeId: scNode, ...attExtra}, myNode === scNode)
        } else {
          addRite('scarecrow-cut', `Cut Knot (${scNode})`, {type: 'beginCut', nodeId: scNode, ...attExtra}, myNode === scNode)
        }
      }
      return actions
    }

    // Queen: exact SEAL_NODES=['mouth','tribute-door'] + self cutWeb when webbed
    if (hauntType === 'queen') {
      if (you.webbed) addRite('queen-cut-self', 'Cut Web (free self)', {type: 'cutWeb', nodeId: myNode}, true)
      const ventSealed = Boolean(h.seals?.vent?.sealed)
      const doorSealed = Boolean(h.seals?.door?.sealed)
      if (!ventSealed) addRite('queen-seal-mouth', 'Seal (mouth)', {type: 'beginSeal', anchorNodeId: 'mouth'}, myNode === 'mouth')
      if (!doorSealed) addRite('queen-seal-tribute-door', 'Seal (tribute-door)', {type: 'beginSeal', anchorNodeId: 'tribute-door'}, myNode === 'tribute-door')
      if (!you.webbed) addRite('queen-web', `Cut Web (${myNode})`, {type: 'cutWeb', nodeId: myNode})
      for (const pl of players.filter(p => p.id !== playerId && (p.webbed || p.frozen))) {
        addRite(`queen-thaw-${pl.id}`, `Thaw ${pl.name || pl.id}`, {type: 'thawTouch', targetId: pl.id})
      }
      return actions
    }

    // Brute: show Board Door only when barricade is damaged
    if (hauntType === 'brute') {
      if (!h.barricade || h.barricade.hp < h.barricade.maxHp) {
        addRite('brute-board', 'Board Door (spine)', {type: 'beginBoard', nodeId: 'spine'})
      }
      addRite('brute-wipe', 'Wipe Mark (mouth)', {type: 'beginWipe', nodeId: 'mouth'})
      return actions
    }

    // Standard rites: exact objective nodeId + attemptId (never blind inv[0] itemId!)
    for (const rite of HAUNT_RITES[hauntType] || []) {
      const rNode = rite.node || myNode
      const lbl = rite.node ? `${rite.label} (${rite.node})` : rite.label
      addRite(`rite-${rite.id}`, lbl, {
        type: rite.id,
        nodeId: rNode,
        ...(ATTEMPT_ID_HAUNTS.has(hauntType) ? attExtra : {}),
        ...(hauntType === 'werewolf' && rite.id === 'silverStrike' ? {silver: true} : {}),
      })
    }
  }

  return actions
}
