// Non-AR solo roguelite director wrapping all 34 unaltered Horror Haunt engines.
// Decouples AR camera/anchors/LAN ONLY: zero engine state mutation, zero rebalancing.
// Uses official engine.setLoadout(), BFS move routing, real PREP scavenging, auto holdAck,
// snapshot-authoritative sync emission, and night/KidMode persistence.

import {
  bfsPath,
  computeSafeLampWords,
  extractAttemptId,
  extractLampSlotWords,
  finishCommandForHold,
  getContextualActions,
  isHoldReadyToFinish,
} from './haunt-actions.js'

const MOTION_HAUNTS = new Set([
  'golem', 'llorona', 'hanged', 'shoggoth', 'deep-one', 'star-spawn',
  'sage', 'kraken', 'hunter', 'mimic', 'moult',
])
const SOUND_HAUNTS = new Set(['camazotz'])

export function extractBossState(hauntType, snap) {
  if (!snap || hauntType === 'flood') return {monsterNode: null, monsterPresent: false}
  const h = snap.haunt || {}
  const candidates = [
    hauntType === 'mimic' ? h.android : null,
    hauntType === 'spitter' ? h.spitter : null,
    hauntType === 'crimson-jack' ? snap.jack : null,
    h.darkness, h.brute, h.hunter, h.mech, h.scarecrow,
    hauntType ? h[hauntType] : null,
    snap.beast,
    h.beast,
    h.boss,
    snap.creature,
  ]
  for (const c of candidates) {
    if (!c || typeof c !== 'object') continue
    if (c.present === false) continue
    if (c.nodeId || c.node) {
      return {monsterNode: c.nodeId || c.node, monsterPresent: true}
    }
  }
  return {monsterNode: null, monsterPresent: false}
}

export function extractEnemies(snap) {
  const list = snap?.haunt?.enemies || snap?.haunt?.creatures || snap?.creatures || []
  if (!Array.isArray(list)) return []
  return list
    .filter(e => e && e.alive !== false && (e.hp === undefined || e.hp > 0) && e.nodeId)
    .map(e => ({
      id: e.id || 'enemy',
      nodeId: e.nodeId,
      kind: e.kind || e.species || 'attacker',
      hp: Number.isFinite(e.hp) ? e.hp : null,
      stunned: Number(e.stunnedMs || 0) > 0,
    }))
}

export const CARD_STORAGE_KEY = 'hg-haunt-basement-card-v1'
export const NIGHT_STORAGE_KEY = 'hg-haunt-basement-night-v1'
export const INTRO_STORAGE_KEY = 'hg-haunt-basement-intro-seen'
export const SOLO_PLAYER_ID = 'solo-player'

export const BASEMENT_NODES = Object.freeze([
  Object.freeze({id: 'hall', label: 'Entry Hall', x: -5.2, z: -4.2}),
  Object.freeze({id: 'hall-fork', label: 'Hall Fork', x: -1.6, z: -3.2}),
  Object.freeze({id: 'tribute-door', label: 'Tribute Door', x: 4.8, z: -4.4}),
  Object.freeze({id: 'spine', label: 'Central Spine', x: 0.0, z: 0.2}),
  Object.freeze({id: 'corner-a', label: 'West Corner', x: -5.0, z: 3.8}),
  Object.freeze({id: 'corner-b', label: 'East Corner', x: 5.0, z: 4.0}),
  Object.freeze({id: 'mouth', label: 'Cellar Mouth', x: 5.6, z: -0.4}),
])

const NODE_BY_ID = new Map(BASEMENT_NODES.map(n => [n.id, n]))

const BOSS_HIT_CMD = Object.freeze({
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

const DEFAULT_BOX_PLACES = Object.freeze([
  'hall', 'hall-fork', 'tribute-door', 'spine', 'corner-a', 'corner-b', 'mouth',
])

// Minotaur requires PREP_FOUND_MIN=3 with 1 carried offering per player, no drop command,
// and no PREP deliver, so solo mode honestly provides 2 virtual backup seats (3 total).
const SOLO_SEAT_MIN = Object.freeze({
  minotaur: 3,
})

export function nearestNodeForPosition(x, z) {
  let best = BASEMENT_NODES[0]
  let bestD2 = Infinity
  for (const node of BASEMENT_NODES) {
    const dx = x - node.x
    const dz = z - node.z
    const d2 = dx * dx + dz * dz
    if (d2 < bestD2) {
      bestD2 = d2
      best = node
    }
  }
  return best
}

export function nodePosition(nodeId) {
  const n = NODE_BY_ID.get(nodeId) || BASEMENT_NODES[0]
  return {x: n.x, z: n.z, id: n.id, label: n.label}
}

export function firstStarterForBelief(imports, beliefId) {
  const bagItems = imports?.bagItems || {}
  const badgeItems = imports?.badgeItems || []
  const match = badgeItems.find(it => bagItems[it.id]?.belief === beliefId)
  if (match) return match.id
  const bagMatch = Object.entries(bagItems).find(([, v]) => v?.belief === beliefId)
  return bagMatch ? bagMatch[0] : null
}

export function defaultCardLook(imports) {
  const beliefs = imports?.rosterMeta?.beliefs || []
  const professions = imports?.rosterMeta?.professions || []
  const defaultBelief = beliefs[0]?.id || 'belief-1'
  const defaultProf = professions[0]?.id || 'profession-1'
  const starter = firstStarterForBelief(imports, defaultBelief)
  return {
    headIndex: 0,
    number: 'ID-001',
    name: 'Hunter',
    beliefId: defaultBelief,
    professionId: defaultProf,
    starterItemId: starter,
    starterItemIds: starter ? [starter] : [],
    clipN: 14,
    photoId: 'character',
    hairColorIndex: 0,
    skinIndex: 3,
    faceStyle: 0,
    cardBackPage: 0,
  }
}

export function loadCardLook(imports, storage = globalThis.localStorage) {
  const base = defaultCardLook(imports)
  if (!storage) return base
  try {
    const raw = storage.getItem(CARD_STORAGE_KEY)
    if (!raw) return base
    const parsed = JSON.parse(raw)
    if (!parsed || typeof parsed !== 'object') return base
    const beliefId = parsed.beliefId && imports?.bagData?.phrases?.[parsed.beliefId]
      ? parsed.beliefId
      : base.beliefId
    const bagItems = imports?.bagItems || {}
    const candidateStarter = parsed.starterItemId || (Array.isArray(parsed.starterItemIds) ? parsed.starterItemIds[0] : null)
    const starterItemId = candidateStarter && bagItems[candidateStarter]?.belief === beliefId
      ? candidateStarter
      : firstStarterForBelief(imports, beliefId)
    return {
      ...base,
      ...parsed,
      beliefId,
      starterItemId,
      starterItemIds: starterItemId ? [starterItemId] : [],
      clipN: Number.isInteger(parsed.clipN) && parsed.clipN >= 1 && parsed.clipN <= 30 ? parsed.clipN : base.clipN,
    }
  } catch {
    return base
  }
}

export function saveCardLook(card, storage = globalThis.localStorage) {
  if (!storage || !card) return false
  try {
    storage.setItem(CARD_STORAGE_KEY, JSON.stringify(card))
    return true
  } catch {
    return false
  }
}

function loadNightState(imports, storage) {
  const fresh = imports.createNight()
  if (!storage) return fresh
  try {
    const raw = storage.getItem(NIGHT_STORAGE_KEY)
    if (!raw) return fresh
    const parsed = JSON.parse(raw)
    if (!parsed || typeof parsed !== 'object') return fresh
    return {
      ...fresh,
      haunts: Number.isFinite(parsed.haunts) ? parsed.haunts : fresh.haunts,
      played: Array.isArray(parsed.played) ? parsed.played.slice(-64) : fresh.played,
      kid: Boolean(parsed.kid),
      taught: Boolean(parsed.taught),
      players: parsed.players && typeof parsed.players === 'object' ? parsed.players : fresh.players,
    }
  } catch {
    return fresh
  }
}

function saveNightState(night, storage) {
  if (!storage || !night) return false
  try {
    storage.setItem(NIGHT_STORAGE_KEY, JSON.stringify({
      haunts: night.haunts || 0,
      played: Array.isArray(night.played) ? night.played : [],
      kid: Boolean(night.kid),
      taught: Boolean(night.taught),
      players: night.players || {},
    }))
    return true
  } catch {
    return false
  }
}

function makeSeed(input) {
  if (Number.isInteger(input) && input >= 0) return input >>> 0
  const wc = globalThis.crypto
  if (wc && typeof wc.getRandomValues === 'function') {
    const buf = new Uint32Array(1)
    wc.getRandomValues(buf)
    return buf[0] & 0x7fffffff
  }
  return 1337
}

const FALLBACK_ENGINE_NODE_POS = Object.freeze({
  hall: [2, 0, 2],
  'hall-fork': [5, 0, 2],
  'tribute-door': [8, 0, 2],
  spine: [5, 0, 5],
  'corner-a': [2, 0, 5],
  'corner-b': [2, 0, 8],
  mouth: [8, 0, 5],
})

function buildEngineNodePositions(imports) {
  const layouts = imports?.contract?.layouts
  const layout = Array.isArray(layouts)
    ? (layouts.find(l => l.roomId === 'minotaur-room-a') || layouts[0])
    : null
  if (!layout || !layout.placements || !Array.isArray(layout.anchors)) {
    return FALLBACK_ENGINE_NODE_POS
  }
  const out = {...FALLBACK_ENGINE_NODE_POS}
  for (const [nodeId, anchorId] of Object.entries(layout.placements)) {
    const a = layout.anchors.find(x => x.id === anchorId)
    if (a && Array.isArray(a.position) && a.position.length === 3) {
      out[nodeId] = a.position.slice()
    }
  }
  return out
}

function forwardFromQuat(qx, qy, qz, qw) {
  const len = Math.hypot(qx, qy, qz, qw) || 1
  const x = qx / len, y = qy / len, z = qz / len, w = qw / len
  return [-2 * (x * z + w * y), -2 * (y * z - w * x), -(1 - 2 * (x * x + y * y))]
}

function quatFromForward(fx, fy, fz) {
  const len = Math.hypot(fx, fy, fz) || 1
  const nx = fx / len, ny = Math.max(-1, Math.min(1, fy / len)), nz = fz / len
  const yaw = Math.atan2(-nx, -nz)
  const pitch = Math.asin(ny)
  const cy = Math.cos(yaw * 0.5), sy = Math.sin(yaw * 0.5)
  const cp = Math.cos(pitch * 0.5), sp = Math.sin(pitch * 0.5)
  // YXZ Euler (0 roll): forward = (-sin(yaw)*cos(pitch), sin(pitch), -cos(yaw)*cos(pitch))
  return [cy * sp, sy * cp, -sy * sp, cy * cp]
}

export function createRogueliteDirector({imports, storage = globalThis.localStorage, onChange = null} = {}) {
  if (!imports?.factories || !imports?.withNight || !imports?.createNight) {
    throw new TypeError('createRogueliteDirector requires Horror Haunt imports')
  }

  const engineNodePos = buildEngineNodePositions(imports)
  let card = loadCardLook(imports, storage)
  let night = loadNightState(imports, storage)
  let engine = null
  let activeHauntType = null
  let activeSeed = 42
  let activeGameType = imports.defaultGameType || 'haunt'
  let gameOverlay = null
  let virtualAllies = []
  let lampWordChoices = null
  let nowMs = 1000
  let poseAccum = 0
  let holdAckAccum = 0
  let moveRetryAccum = 0
  let cmdSeq = 0
  let runNumber = 0
  let currentNodeId = BASEMENT_NODES[0].id
  let lastResult = null
  let allStoppedLocal = false
  let lastSnapshot = null
  let lastKnownGen = 0
  let lastSyncSig = ''

  const getGen = () => {
    try {
      const snap = engine?.getSnapshot?.(SOLO_PLAYER_ID)
      if (Number.isInteger(snap?.stopGeneration)) return snap.stopGeneration
      if (Number.isInteger(snap?.stop?.generation)) return snap.stop.generation
      if (Number.isInteger(snap?.haunt?.stopGeneration)) return snap.haunt.stopGeneration
      const live = engine?._live?.() || engine?._core?.() || null
      if (Number.isInteger(live?.stopGeneration)) return live.stopGeneration
      if (Number.isInteger(live?.eng?._state?.stopGeneration)) return live.eng._state.stopGeneration
    } catch { /* ignore */ }
    return lastKnownGen
  }

  const nextCmdId = (prefix = 'solo') => `${prefix}-${runNumber}-${++cmdSeq}`

  function send(pid, type, extra = {}) {
    if (!engine) return {ok: false, error: {code: 'NO_RUN', message: 'No run started'}}
    const cmd = {
      type,
      commandId: nextCmdId(type),
      stopGeneration: getGen(),
      ...extra,
    }
    const res = engine.dispatch(pid, cmd, nowMs)
    if (res && typeof res === 'object' && Number.isInteger(res.stopGeneration)) {
      lastKnownGen = res.stopGeneration
    }
    return res
  }

  function sendSolo(type, extra = {}) {
    const res = send(SOLO_PLAYER_ID, type, extra)
    lastResult = res
    refreshSnapshot()
    emit(true)
    return res
  }

  // Official engine.setLoadout API ONLY (1 starter belonging strictly to player's belief).
  function applyOfficialLoadout() {
    if (!engine || !card) return
    const validStarter = card.starterItemId && imports.bagItems?.[card.starterItemId]?.belief === card.beliefId
      ? card.starterItemId
      : firstStarterForBelief(imports, card.beliefId)
    if (typeof engine.setLoadout === 'function') {
      engine.setLoadout(SOLO_PLAYER_ID, {
        belief: card.beliefId || null,
        profession: card.professionId || null,
        starter: validStarter || null,
      })
    }
    const allSeats = [SOLO_PLAYER_ID, ...virtualAllies]
    for (const pid of allSeats) {
      send(pid, 'trackingState', {state: 'tracking'})
    }
  }

  // Transform basement (playerPos, camQuat) into engine room coordinates so looking directly at
  // the boss in the 3D basement aligns within < 1 deg of the boss in engine gaze checks (e.g. Scarecrow).
  function reportGazePose(pos = {x: BASEMENT_NODES[0].x, y: 1.55, z: BASEMENT_NODES[0].z}, quat = {x: 0, y: 0, z: 0, w: 1}) {
    if (!engine || typeof engine.reportPose !== 'function') return
    const qx = Number.isFinite(quat?.x) ? quat.x : 0
    const qy = Number.isFinite(quat?.y) ? quat.y : 0
    const qz = Number.isFinite(quat?.z) ? quat.z : 0
    const qw = Number.isFinite(quat?.w) ? quat.w : 1
    const [rawFx, rawFy, rawFz] = forwardFromQuat(qx, qy, qz, qw)
    const bx = Number.isFinite(pos?.x) ? pos.x : BASEMENT_NODES[0].x
    const by = Number.isFinite(pos?.y) ? pos.y : 1.55
    const bz = Number.isFinite(pos?.z) ? pos.z : BASEMENT_NODES[0].z
    const bossInfo = extractBossState(activeHauntType, lastSnapshot)
    const targetNodeId = bossInfo.monsterNode || 'mouth'
    const bTgt = nodePosition(targetNodeId)
    const eTgt = engineNodePos[targetNodeId] || engineNodePos.mouth
    const allSeats = [SOLO_PLAYER_ID, ...virtualAllies]

    for (const pid of allSeats) {
      const seatSnap = pid === SOLO_PLAYER_ID ? lastSnapshot : engine.getSnapshot?.(pid)
      const seatNode = seatSnap?.you?.nodeId || currentNodeId
      const eSrc = engineNodePos[seatNode] || engineNodePos.hall
      const bSrcX = pid === SOLO_PLAYER_ID ? bx : nodePosition(seatNode).x
      const bSrcZ = pid === SOLO_PLAYER_ID ? bz : nodePosition(seatNode).z
      const bDx = bTgt.x - bSrcX
      const bDz = bTgt.z - bSrcZ
      const eDx = eTgt[0] - eSrc[0]
      const eDz = eTgt[2] - eSrc[2]
      let rotation
      if (Math.hypot(bDx, bDz) > 0.05 && Math.hypot(eDx, eDz) > 0.05 && Math.hypot(rawFx, rawFz) > 1e-4) {
        const relAngle = Math.atan2(rawFx, rawFz) - Math.atan2(bDx, bDz)
        const eAngle = Math.atan2(eDx, eDz) + relAngle
        const horiz = Math.sqrt(Math.max(0, 1 - rawFy * rawFy))
        rotation = quatFromForward(Math.sin(eAngle) * horiz, rawFy, Math.cos(eAngle) * horiz)
      } else {
        const qLen = Math.hypot(qx, qy, qz, qw) || 1
        rotation = [qx / qLen, qy / qLen, qz / qLen, qw / qLen]
      }
      const position = [eSrc[0], by, eSrc[2]]
      engine.reportPose(pid, {position, rotation, trackingState: 'tracking'}, nowMs)
    }
  }

  function resolveHauntType(requested) {
    if (requested && requested !== 'auto' && imports.factories[requested]) {
      return requested
    }
    if (typeof imports.pickHaunt === 'function') {
      try {
        const starter = card.starterItemId || firstStarterForBelief(imports, card.beliefId)
        const party = [{
          items: starter ? [starter] : [],
          profession: card.professionId || 'profession-1',
        }]
        // Pass count: 4 because solo director seats virtual backup allies for multi-player haunts.
        const pick = imports.pickHaunt(party, {played: night.played || [], count: 4})
        if (pick?.type && imports.factories[pick.type]) return pick.type
      } catch { /* fall through */ }
    }
    return imports.factories.minotaur ? 'minotaur' : imports.hauntIds[0]
  }

  function refreshSnapshot() {
    if (!engine) {
      lastSnapshot = null
      return null
    }
    try {
      lastSnapshot = engine.getSnapshot(SOLO_PLAYER_ID)
      if (lastSnapshot?.you?.nodeId) currentNodeId = lastSnapshot.you.nodeId
      if (Number.isInteger(lastSnapshot?.stopGeneration)) lastKnownGen = lastSnapshot.stopGeneration
      else if (Number.isInteger(lastSnapshot?.stop?.generation)) lastKnownGen = lastSnapshot.stop.generation
    } catch {
      lastSnapshot = null
    }
    return lastSnapshot
  }

  function startRun({hauntType = 'auto', seed = null, kidMode = null, gameType = null} = {}) {
    const resolvedType = resolveHauntType(hauntType)
    const factory = imports.factories[resolvedType]
    if (typeof factory !== 'function') {
      throw new Error(`Unknown Horror Haunt type: ${String(hauntType)}`)
    }
    if (typeof kidMode === 'boolean') night.kid = kidMode
    if (gameType) activeGameType = gameType

    // H5: Preserve ALL-STOP latch across startRun(), resetRun(), nextFloor(), and Haunt Encounter switches until explicitly resumed.
    const preserveStop = allStoppedLocal
    runNumber += 1
    activeHauntType = resolvedType
    activeSeed = makeSeed(seed)
    lampWordChoices = null
    nowMs = 1000
    poseAccum = 0
    holdAckAccum = 0
    moveRetryAccum = 0
    allStoppedLocal = preserveStop
    lastKnownGen = 0
    lastSyncSig = ''
    currentNodeId = BASEMENT_NODES[0].id
    lastResult = null

    const bare = factory({
      roomId: 'minotaur-room-a',
      seed: activeSeed,
      startAt: nowMs,
    })
    engine = imports.withNight(bare, resolvedType, {
      seed: activeSeed,
      night,
      clock: () => nowMs,
      boxPlaces: () => DEFAULT_BOX_PLACES,
    })

    if (typeof imports.createGameTypeOverlay === 'function') {
      try {
        gameOverlay = imports.createGameTypeOverlay({gameType: activeGameType, seed: activeSeed})
      } catch {
        gameOverlay = null
      }
    }

    const minP = Math.max(1, imports.minPlayers?.[resolvedType] || 1, SOLO_SEAT_MIN[resolvedType] || 1)
    virtualAllies = []
    engine.addPlayer({id: SOLO_PLAYER_ID, name: card.name || 'Hunter', nodeId: currentNodeId})
    for (let i = 2; i <= minP; i++) {
      const allyId = `solo-ally-${i}`
      virtualAllies.push(allyId)
      engine.addPlayer({id: allyId, name: `Ally ${i}`, nodeId: currentNodeId})
    }

    applyOfficialLoadout()
    const beginRes = send(SOLO_PLAYER_ID, 'begin')
    reportGazePose()
    applyOfficialLoadout()
    if (allStoppedLocal) send(SOLO_PLAYER_ID, 'allStop')
    lastResult = beginRes
    refreshSnapshot()
    saveNightState(night, storage)
    emit(true)
    return {
      ok: Boolean(beginRes?.ok),
      hauntType: resolvedType,
      seed: activeSeed,
      virtualAllies: virtualAllies.slice(),
      phase: getPhase(),
      result: beginRes,
    }
  }

  function getPhase() {
    if (!engine) return 'IDLE'
    try {
      return engine.getPhase()
    } catch {
      return lastSnapshot?.phase || 'IDLE'
    }
  }

  function walkRealPathFor(pid, targetNodeId) {
    let snap = pid === SOLO_PLAYER_ID ? refreshSnapshot() : (engine?.getSnapshot?.(pid) || null)
    const nodes = snap?.nodes || []
    let at = snap?.you?.nodeId || currentNodeId
    if (!targetNodeId || at === targetNodeId) return true
    const path = bfsPath(nodes, at, targetNodeId, snap?.haunt?.blockedEdges)
    for (const hop of path) {
      nowMs += 100
      engine.advanceTo(nowMs)
      const res = send(pid, 'move', {toNodeId: hop})
      if (!res.ok) return false
      snap = pid === SOLO_PLAYER_ID ? refreshSnapshot() : (engine?.getSnapshot?.(pid) || null)
      at = snap?.you?.nodeId || hop
    }
    return at === targetNodeId
  }

  function walkRealPath(targetNodeId) {
    return walkRealPathFor(SOLO_PLAYER_ID, targetNodeId)
  }

  // Completes PREP using ONLY genuine engine commands (move via BFS, pickup/drop, pickupItem, reportPose, start).
  // ZERO private engine state mutation.
  function completePrep() {
    if (!engine) return {ok: false, error: {code: 'NO_RUN', message: 'No run started'}}
    if (getPhase() === 'LOBBY') send(SOLO_PLAYER_ID, 'begin')
    if (getPhase() !== 'PREP') return {ok: true, phase: getPhase()}

    reportGazePose()
    nowMs += 200
    engine.advanceTo(nowMs)
    let startRes = send(SOLO_PLAYER_ID, 'start')
    if (startRes.ok) {
      lastResult = startRes
      refreshSnapshot()
      saveNightState(night, storage)
      emit(true)
      return startRes
    }

    const touched = new Set()
    for (let stepIdx = 0; stepIdx < 32 && getPhase() === 'PREP'; stepIdx++) {
      nowMs += 120
      engine.advanceTo(nowMs)
      reportGazePose()
      const snap = refreshSnapshot()
      const prep = snap?.haunt?.prep
      if (prep && Number.isFinite(prep.need) && prep.found >= prep.need) {
        startRes = send(SOLO_PLAYER_ID, 'start')
        if (startRes.ok) break
      }

      // Minotaur: walk solo-player + virtual backup seats to pick up 3 genuine staged offerings
      if (activeHauntType === 'minotaur' && Array.isArray(snap?.offerings)) {
        const seats = [SOLO_PLAYER_ID, ...virtualAllies]
        for (const pid of seats) {
          const curSnap = refreshSnapshot()
          const curPrep = curSnap?.haunt?.prep
          if (curPrep && Number.isFinite(curPrep.need) && curPrep.found >= curPrep.need) break
          const pInfo = (curSnap?.players || []).find(p => p.id === pid)
          if (pInfo?.carryingOfferingId) {
            touched.add(pInfo.carryingOfferingId)
            continue
          }
          const nextOff = (curSnap?.offerings || []).find(o => o.state === 'STAGED' && o.nodeId && !touched.has(o.id))
          if (!nextOff) break
          if (!walkRealPathFor(pid, nextOff.nodeId)) continue
          const pickRes = send(pid, 'pickup', {offeringId: nextOff.id})
          if (pickRes.ok) touched.add(nextOff.id)
          else touched.add(nextOff.id)
        }
        const postSnap = refreshSnapshot()
        if (postSnap?.haunt?.prep?.found >= postSnap?.haunt?.prep?.need) {
          startRes = send(SOLO_PLAYER_ID, 'start')
          if (startRes.ok) break
        }
        continue
      }

      // Legacy PREP haunts (dracula, queen, talos, golem, drowned, clown, werewolf, cerberus, fairy, demon, troll)
      const items = Array.isArray(snap?.items) ? snap.items : []
      const nextIt = items.find(i => i.state === 'STAGED' && i.nodeId && !touched.has(i.id))
      if (!nextIt) break
      if (!walkRealPath(nextIt.nodeId)) {
        touched.add(nextIt.id)
        continue
      }
      const pickRes = send(SOLO_PLAYER_ID, 'pickupItem', {itemId: nextIt.id})
      touched.add(nextIt.id)
      if (!pickRes.ok && pickRes.error?.code === 'INVENTORY_FULL') {
        send(SOLO_PLAYER_ID, 'dropItem', {itemId: snap?.you?.inventory?.[0]?.id || snap?.you?.inventory?.[0]})
      }
      startRes = send(SOLO_PLAYER_ID, 'start')
      if (startRes.ok) break
    }

    if (getPhase() === 'PREP') {
      reportGazePose()
      startRes = send(SOLO_PLAYER_ID, 'start')
    }
    if (activeHauntType === 'minotaur' && getPhase() === 'R1' && virtualAllies.length > 0) {
      walkRealPathFor(virtualAllies[0], 'tribute-door')
    }
    lastResult = startRes
    refreshSnapshot()
    saveNightState(night, storage)
    emit(true)
    return startRes
  }

  function step(dtSec, playerPosXZ = null, camQuat = null) {
    if (!engine) return getState()
    const dt = Number.isFinite(dtSec) ? Math.max(0, Math.min(dtSec, 0.25)) : 0
    const ph = getPhase()
    const isStopped = allStoppedLocal || ph === 'STOPPED' || Boolean(lastSnapshot?.hostPaused)
    if (isStopped) return getState()

    nowMs += Math.round(dt * 1000)
    engine.advanceTo(nowMs)

    let lastPlayerXZ = null
    let motionAccum = 0
    let allyAccum = 0

    // Snapshot-authoritative node tracking with BFS hop routing (never drifts from engine)
    let snap = refreshSnapshot()
    let movedRecently = false
    if (playerPosXZ && Number.isFinite(playerPosXZ.x) && Number.isFinite(playerPosXZ.z)) {
      const targetNode = nearestNodeForPosition(playerPosXZ.x, playerPosXZ.z)
      const engineNode = snap?.you?.nodeId || currentNodeId
      if (targetNode.id !== engineNode) {
        movedRecently = true
        moveRetryAccum += dt
        if (moveRetryAccum >= 0.15) {
          moveRetryAccum = 0
          const path = bfsPath(snap?.nodes || [], engineNode, targetNode.id, snap?.haunt?.blockedEdges)
          if (path.length > 0) {
            send(SOLO_PLAYER_ID, 'move', {toNodeId: path[0]})
          }
        }
      } else {
        moveRetryAccum = 0
      }
      lastPlayerXZ = playerPosXZ

      poseAccum += dt
      if (poseAccum >= 0.25) {
        poseAccum = 0
        reportGazePose({x: playerPosXZ.x, y: 1.55, z: playerPosXZ.z}, camQuat || {x: 0, y: 0, z: 0, w: 1})
      }
    }

    // Non-AR stillness/motion and sound telemetry for haunts requiring it
    if (MOTION_HAUNTS.has(activeHauntType) && !['LOBBY', 'PREP', 'COMPLETE', 'FAILED'].includes(ph)) {
      const rit = snap?.haunt?.ritual || {}
      send(SOLO_PLAYER_ID, 'reportMotion', {
        isStill: !movedRecently,
        speedMps: movedRecently ? 1.5 : 0,
        moving: movedRecently,
        cutting: Boolean(rit.cutLive),
      })
    }
    if (SOUND_HAUNTS.has(activeHauntType) && !['LOBBY', 'PREP', 'COMPLETE', 'FAILED'].includes(ph)) {
      send(SOLO_PLAYER_ID, 'reportSound', {level: 0.05, sampledAtMs: nowMs})
    }
    void lastPlayerXZ; void motionAccum; void allyAccum

    // Automatic holdAck lease renewal (< 1500ms) and auto-finish for timed holds only
    snap = refreshSnapshot()
    const activeHold = snap?.you?.hold || snap?.you?.channel || null
    if (activeHold && typeof activeHold === 'object') {
      holdAckAccum += dt
      if (holdAckAccum >= 0.45 && activeHold.id) {
        holdAckAccum = 0
        send(SOLO_PLAYER_ID, 'holdAck', {channelId: activeHold.id})
      }
      if (isHoldReadyToFinish(activeHauntType, activeHold, snap, snap?.at ?? nowMs)) {
        const fin = finishCommandForHold(activeHauntType, activeHold, snap)
        if (fin) {
          const finRes = send(SOLO_PLAYER_ID, fin.type, fin)
          if (finRes?.ok) holdAckAccum = 0
        }
      }
    } else {
      holdAckAccum = 0
    }

    // Cooperating virtual allies: keep holds alive, dodge, revive downed solo player, and assist multi-seat objectives
    if (virtualAllies.length > 0 && ['R1', 'R2', 'R3'].includes(ph)) {
      const allySet = new Set(virtualAllies)
      for (const atk of snap?.haunt?.attacks || snap?.haunt?.tells || []) {
        const rem = Number.isFinite(atk?.hitInMs)
          ? atk.hitInMs
          : (Number.isFinite(atk?.hitAt) ? atk.hitAt - nowMs : Infinity)
        if (rem < 0 || rem > 500) continue
        if (allySet.has(atk?.targetId)) {
          send(atk.targetId, 'sidestep', {direction: 'left', ...(atk.id ? {attackId: atk.id} : {})})
        } else if (!atk?.targetId) {
          for (const pl of snap?.players || []) {
            if (!allySet.has(pl.id)) continue
            const hitNode = (Array.isArray(atk?.nodeIds) && atk.nodeIds.includes(pl.nodeId)) || atk?.nodeId === pl.nodeId || atk?.targetNode === pl.nodeId
            if (hitNode) send(pl.id, 'sidestep', {direction: 'left', ...(atk.id ? {attackId: atk.id} : {})})
          }
        }
      }
      const bestAdjacentNode = (nodes, cur, targetId, blockedEdges) => {
        const conns = (nodes.find(n => n.id === targetId)?.connections || []).filter(cid => cid !== targetId)
        if (conns.includes(cur)) return cur
        let best = null
        let bestLen = Infinity
        for (const c of conns) {
          const path = bfsPath(nodes, cur, c, blockedEdges)
          if (path.length > 0 && path.length < bestLen) {
            bestLen = path.length
            best = c
          }
        }
        return best || conns[0] || 'hall'
      }
      const moveAllyToward = (aid, targetNode) => {
        if (!targetNode) return false
        const aSnap = engine?.getSnapshot?.(aid)
        const cur = aSnap?.you?.nodeId
        if (cur === targetNode) return true
        const hop = bfsPath(aSnap?.nodes || snap?.nodes || [], cur, targetNode, aSnap?.haunt?.blockedEdges)[0]
        if (hop) send(aid, 'move', {toNodeId: hop})
        return false
      }
      const strikeNearestEnemy = (aid, aSnap) => {
        const list = (aSnap?.haunt?.enemies || aSnap?.haunt?.creatures || aSnap?.creatures || []).filter(e => e && e.alive !== false && (e.hp === undefined || e.hp > 0))
        if (!list.length) return false
        const tIds = aSnap?.you?.strikeTargets || aSnap?.haunt?.strikeTargets || []
        const inRange = list.find(e => tIds.includes(e.id))
        if (inRange) {
          send(aid, 'strike', {targetId: inRange.id})
          return true
        }
        moveAllyToward(aid, list[0].nodeId)
        return true
      }

      // Compute Kraken role assignments cleanly across resting throwers
      let krakenThrower = null
      let krakenLighters = []
      if (activeHauntType === 'kraken' && ph === 'R3') {
        const resting = new Set(snap?.haunt?.water?.resting || [])
        const soloHoldingLight = snap?.you?.hold?.kind === 'kraken-light'
        const allReady = [SOLO_PLAYER_ID, ...virtualAllies]
        if (soloHoldingLight) {
          krakenLighters = [SOLO_PLAYER_ID, virtualAllies[0]]
          krakenThrower = virtualAllies.find(id => id !== virtualAllies[0] && !resting.has(id)) || virtualAllies[1] || null
        } else {
          krakenThrower = allReady.find(id => !resting.has(id)) || virtualAllies[0]
          krakenLighters = allReady.filter(id => id !== krakenThrower).slice(0, 2)
        }
      }

      for (let i = 0; i < virtualAllies.length; i++) {
        const aid = virtualAllies[i]
        const aSnap = engine?.getSnapshot?.(aid)
        const aYou = aSnap?.you || {}
        const aHold = aYou.hold || aYou.channel || null
        const frozenAny = (snap.players || []).find(p => p.frozen?.freezeId || p.frozen?.id)
        const frozenId = frozenAny ? (frozenAny.frozen.freezeId || frozenAny.frozen.id) : null
        const krakenDenied = activeHauntType === 'kraken'
          ? (snap.haunt?.deniedNode || (snap.haunt?.crush?.state === 'denied' ? snap.haunt?.crush?.nodeId : null))
          : null

        // Cancel incompatible active holds so allies switch roles immediately without ALREADY_CHANNELLING
        if (aHold?.id) {
          let shouldCancel = false
          if (activeHauntType === 'hunter' && i === 0 && (frozenAny || snap?.you?.downed) && aHold.kind === 'mirror') shouldCancel = true
          if (activeHauntType === 'kraken' && aHold.kind === 'kraken-light' && ((krakenDenied && i === 0) || aid === krakenThrower)) shouldCancel = true
          if (activeHauntType === 'shoggoth' && aHold.kind === 'shoggoth-circle' && snap.haunt?.ritual?.stage !== 'circle' && snap.haunt?.ritual?.stage !== 'banish') shouldCancel = true
          if (activeHauntType === 'shoggoth' && aHold.kind === 'shoggoth-touch' && snap.haunt?.ritual?.cure?.calm === false) shouldCancel = true
          if (activeHauntType === 'shoggoth' && snap?.you?.downed && aHold.kind !== 'shoggoth-mirror') shouldCancel = true
          if (shouldCancel) {
            send(aid, 'cancel', {channelId: aHold.id})
          } else {
            send(aid, 'holdAck', {channelId: aHold.id})
            if (MOTION_HAUNTS.has(activeHauntType)) send(aid, 'reportMotion', {isStill: true, speedMps: 0, moving: false})
            if (isHoldReadyToFinish(activeHauntType, aHold, aSnap, aSnap?.at ?? nowMs)) {
              const fin = finishCommandForHold(activeHauntType, aHold, aSnap)
              if (fin) send(aid, fin.type, fin)
            }
            continue
          }
        }
        if (aYou.downed) continue
        // Revive solo player if downed
        if (snap?.you?.downed) {
          if (moveAllyToward(aid, snap.you.nodeId)) {
            send(aid, 'revive', {targetId: SOLO_PLAYER_ID})
          }
          continue
        }
        // Revive any other downed ally
        const downedOther = (snap.players || []).find(p => p.id !== aid && p.id !== SOLO_PLAYER_ID && p.connected && p.downed)
        if (downedOther) {
          if (moveAllyToward(aid, downedOther.nodeId)) {
            send(aid, 'revive', {targetId: downedOther.id})
          }
          continue
        }
        // Per-haunt cooperative roles (100% legal engine commands, ZERO private mutation)
        if (activeHauntType === 'hunter') {
          if (frozenAny && frozenId && i === 0) {
            if (moveAllyToward(aid, frozenAny.nodeId)) send(aid, 'beginThaw', {targetId: frozenAny.id, freezeId: frozenId})
          } else if (ph === 'R3' && snap.haunt?.hunter?.present && !snap.haunt?.hunter?.pinned && (aSnap?.you?.strikeTargets || []).includes('hunter')) {
            send(aid, 'strike', {targetId: 'hunter'})
          } else if (ph === 'R1' || (ph === 'R2' && (aSnap?.haunt?.enemies || []).some(e => e && e.alive !== false))) {
            if (!strikeNearestEnemy(aid, aSnap) && i === 0 && moveAllyToward(aid, snap.haunt?.mirror?.nodeId || 'spine')) {
              send(aid, 'beginMirror', {})
            }
          } else if (i === 0 && moveAllyToward(aid, snap.haunt?.mirror?.nodeId || 'spine')) {
            send(aid, 'beginMirror', {})
          }
        } else if (activeHauntType === 'mech') {
          const mech = snap.haunt?.mech || snap.haunt?.boss || {}
          const watchNode = snap.haunt?.watch?.nodeId || 'spine'
          const coreNode = snap.haunt?.core?.nodeId || 'mouth'
          const anchorNode = snap.haunt?.defuse?.nodeId || 'spine'
          const coreGone = Boolean(mech.coreRemoved || snap.haunt?.defuse?.open || snap.haunt?.core?.removed)
          if (ph === 'R3' && coreGone) {
            if (moveAllyToward(aid, anchorNode)) send(aid, 'beginDefuse', {watchTargetId: SOLO_PLAYER_ID})
          } else if (ph === 'R3') {
            const strikerId = mech.strikerId || null
            const mechDown = Number(mech.suppressionRemainingMs || 0) > 0 || mech.state === 'SUPPRESSED' || mech.state === 'DOWN'
            if (i === 0) {
              // Ally 0 watches from spine (never watching self, never striker watching)
              const watchTgt = strikerId === SOLO_PLAYER_ID ? (virtualAllies[1] || SOLO_PLAYER_ID) : SOLO_PLAYER_ID
              if (strikerId !== aid && moveAllyToward(aid, watchNode)) {
                send(aid, 'beginWatch', {targetId: watchTgt})
              }
            } else if (i === 1 && mechDown && strikerId !== aid) {
              // Ally 1 pulls core word when Mech is down and not the striker
              if (moveAllyToward(aid, coreNode)) send(aid, 'beginCore', {})
            } else if (!strikeNearestEnemy(aid, aSnap) && !mechDown && mech.present) {
              // Allies 1 & 2 strike Mech together so MIN_DISTINCT_STUNNERS=2 is satisfied
              const mNode = mech.nodeId || coreNode
              if (moveAllyToward(aid, mNode) || (aSnap?.you?.strikeTargets || []).includes('mech')) {
                send(aid, 'strike', {targetId: 'mech'})
              }
            }
          } else {
            strikeNearestEnemy(aid, aSnap)
          }
        } else if (activeHauntType === 'kraken') {
          const denied = snap.haunt?.deniedNode || (snap.haunt?.crush?.state === 'denied' ? snap.haunt?.crush?.nodeId : null)
          const windowNode = snap.haunt?.window?.nodeId || 'mouth'
          const floorWater = (snap.haunt?.water?.floorItems || []).some(fi => fi.count > 0)
          const withdrawn = Boolean(snap.haunt?.boss?.withdrawn)
          if (denied && i === 0) {
            const adj = bestAdjacentNode(aSnap?.nodes || snap?.nodes || [], aYou.nodeId, denied, aSnap?.haunt?.blockedEdges)
            if (moveAllyToward(aid, adj)) send(aid, 'beginClear', {nodeId: denied})
          } else if (ph === 'R3' && aid === krakenThrower && (aYou.inventory || []).length < 3 && floorWater && (withdrawn || (aYou.inventory || []).length === 0 || aYou.nodeId === 'hall')) {
            const flaskNode = (snap.haunt?.water?.floorItems || []).find(fi => fi.count > 0)?.nodeId || 'hall'
            if (moveAllyToward(aid, flaskNode)) {
              const pickRaw = (aYou.nearbyItems || [])[0] || (aSnap?.items || []).find(it => it.state === 'STAGED' && it.nodeId === flaskNode)?.id
              if (pickRaw) send(aid, 'pickupItem', {itemId: typeof pickRaw === 'string' ? pickRaw : pickRaw.id})
            }
          } else if (ph === 'R3' && withdrawn && !denied && (aYou.inventory || []).length < 3 && floorWater) {
            const flaskNode = (snap.haunt?.water?.floorItems || []).find(fi => fi.count > 0)?.nodeId || 'hall'
            if (moveAllyToward(aid, flaskNode)) {
              const pickRaw = (aYou.nearbyItems || [])[0] || (aSnap?.items || []).find(it => it.state === 'STAGED' && it.nodeId === flaskNode)?.id
              if (pickRaw) send(aid, 'pickupItem', {itemId: typeof pickRaw === 'string' ? pickRaw : pickRaw.id})
            }
          } else if (ph === 'R3' && snap.haunt?.crush?.state === 'cleared' && snap.haunt?.boss?.present && !withdrawn) {
            if (aid === krakenThrower) {
              if ((aYou.inventory || []).length > 0) {
                if (moveAllyToward(aid, windowNode)) send(aid, 'throwWater', {targetId: 'kraken'})
              } else {
                strikeNearestEnemy(aid, aSnap)
              }
            } else if (krakenLighters.includes(aid)) {
              if (moveAllyToward(aid, windowNode)) send(aid, 'beginLight', {})
            } else {
              strikeNearestEnemy(aid, aSnap)
            }
          } else {
            strikeNearestEnemy(aid, aSnap)
          }
        } else if (activeHauntType === 'pharaoh') {
          const pharaohNode = snap.haunt?.boss?.nodeId || snap.haunt?.pharaohNode || 'mouth'
          const brazierNode = snap.haunt?.brazierNode || 'hall'
          const torches = Array.isArray(aYou.torches) ? aYou.torches : []
          const litTorch = torches.find(t => t.lit)
          const unlitTorch = torches.find(t => !t.lit)
          const bossStaggered = snap.haunt?.boss?.state === 'STAGGERED' || Number(snap.haunt?.boss?.suppressionRemainingMs || 0) > 0
          const allThreeLitAtMouth = () => {
            const seats = [SOLO_PLAYER_ID, ...virtualAllies]
            if (seats.length < 3) return false
            for (const sid of seats) {
              const oSnap = sid === SOLO_PLAYER_ID ? snap : engine?.getSnapshot?.(sid)
              const oYou = oSnap?.you
              if (!oYou || oYou.downed) return false
              const oLit = Array.isArray(oYou.torches) && oYou.torches.find(t => t.lit && Number(t.litRemainingMs ?? Infinity) > 6000)
              if (!oLit) return false
              if (oYou.nodeId === pharaohNode) continue
              const dist = bfsPath(oSnap?.nodes || snap?.nodes || [], oYou.nodeId, pharaohNode, oSnap?.haunt?.blockedEdges).length
              if (dist > 1) return false
            }
            return true
          }
          if (ph === 'R2' && i === 0) {
            if (unlitTorch?.itemId) {
              if (moveAllyToward(aid, brazierNode)) send(aid, 'beginLight', {itemId: unlitTorch.itemId})
            } else if (!litTorch?.itemId) {
              const ft = (snap.haunt?.floorTorches || []).find(t => t.count > 0)
              if (ft && moveAllyToward(aid, ft.nodeId)) {
                const pickId = (aYou.nearbyItems || [])[0] || (aSnap?.items || []).find(it => it.state === 'STAGED' && it.nodeId === ft.nodeId)?.id
                if (pickId) send(aid, 'pickupItem', {itemId: typeof pickId === 'string' ? pickId : pickId.id})
              }
            } else {
              strikeNearestEnemy(aid, aSnap)
            }
          } else if (ph === 'R3') {
            if (unlitTorch?.itemId) {
              if (moveAllyToward(aid, brazierNode)) send(aid, 'beginLight', {itemId: unlitTorch.itemId})
            } else if (!litTorch?.itemId && (snap.haunt?.floorTorches || []).some(t => t.count > 0)) {
              const ft = (snap.haunt?.floorTorches || []).find(t => t.count > 0)
              if (ft && moveAllyToward(aid, ft.nodeId)) {
                const pickId = (aYou.nearbyItems || [])[0] || (aSnap?.items || []).find(it => it.state === 'STAGED' && it.nodeId === ft.nodeId)?.id
                if (pickId) send(aid, 'pickupItem', {itemId: typeof pickId === 'string' ? pickId : pickId.id})
              }
            } else if (bossStaggered) {
              if (litTorch?.itemId) {
                if (moveAllyToward(aid, pharaohNode)) send(aid, 'beginBurn', {itemId: litTorch.itemId})
              } else {
                strikeNearestEnemy(aid, aSnap)
              }
            } else if (snap.haunt?.boss?.present && i === 0 && allThreeLitAtMouth()) {
              if (moveAllyToward(aid, pharaohNode)) send(aid, 'strike', {targetId: 'pharaoh'})
            } else if (litTorch?.itemId) {
              const nearMummy = (aSnap?.you?.strikeTargets || []).find(t => t !== 'pharaoh')
              if (nearMummy) send(aid, 'strike', {targetId: nearMummy})
              else moveAllyToward(aid, pharaohNode)
            } else {
              strikeNearestEnemy(aid, aSnap)
            }
          } else {
            strikeNearestEnemy(aid, aSnap)
          }
        } else if (activeHauntType === 'shoggoth') {
          const att = extractAttemptId(activeHauntType, aSnap)
          const attE = att !== null ? {attemptId: att} : {}
          const rit = snap.haunt?.ritual || {}
          const nodes = aSnap?.nodes || snap?.nodes || []
          const enemies = (aSnap?.haunt?.enemies || []).filter(e => e && e.alive !== false && (e.hp === undefined || e.hp > 0))
          if (rit.stage === 'possession') {
            const cNode = rit.cure?.nodeId || 'hall'
            const chosenId = rit.chosenId
            if (aid === chosenId) {
              if (moveAllyToward(aid, cNode) && enemies.every(e => e.nodeId !== cNode)) {
                send(aid, 'beginYield', attE)
              }
            } else {
              const shadowNearHall = enemies.some(e => e.nodeId === cNode || bfsPath(nodes, cNode, e.nodeId, aSnap?.haunt?.blockedEdges).length <= 1)
              const chosenHere = (snap.players || []).find(p => p.id === chosenId)?.nodeId === cNode
              if (shadowNearHall) {
                strikeNearestEnemy(aid, aSnap)
              } else if (chosenHere && moveAllyToward(aid, cNode)) {
                send(aid, 'beginTouch', attE)
              } else {
                moveAllyToward(aid, cNode)
              }
            }
          } else if (rit.stage === 'banish') {
            if (i === 0) {
              if (moveAllyToward(aid, rit.circle?.nodeId || 'hall')) send(aid, 'beginCircle', attE)
            } else {
              strikeNearestEnemy(aid, aSnap)
            }
          } else {
            strikeNearestEnemy(aid, aSnap)
          }
        } else if (activeHauntType === 'demon') {
          const offer = snap.haunt?.demon?.offer || snap.haunt?.offer
          if (offer?.id) send(aid, 'refuseBargain', {offerId: offer.id})
          if (i === 0 && moveAllyToward(aid, snap.haunt?.demon?.circleNodeId || 'hall')) {
            send(aid, 'beginCircle', {})
          }
        } else if (activeHauntType === 'minotaur') {
          if (ph === 'R2') {
            strikeNearestEnemy(aid, aSnap)
          } else if (aYou.carryingOfferingId) {
            if (moveAllyToward(aid, 'tribute-door')) {
              send(aid, 'deliver', {offeringId: aYou.carryingOfferingId})
            }
          } else if (i === 0) {
            moveAllyToward(aid, 'tribute-door')
          } else if (ph === 'R1' || ph === 'R3') {
            const nextOff = (snap.offerings || []).find(o => o.state === 'STAGED' && o.nodeId)
            if (nextOff && moveAllyToward(aid, nextOff.nodeId)) {
              send(aid, 'pickup', {offeringId: nextOff.id})
            } else {
              strikeNearestEnemy(aid, aSnap)
            }
          }
        }
      }
    }

    snap = refreshSnapshot()
    const st = getState()
    const enemySig = (st.enemies || []).map(e => `${e.id}@${e.nodeId}`).join(',')
    const sig = `${st.phase}|${st.nodeId}|${st.monsterPresent ? 1 : 0}:${st.monsterNode || ''}|${enemySig}|${st.kidMode}|${st.allStopped}|${(st.boxes || []).map(b => b.state).join(',')}`
    if (sig !== lastSyncSig) {
      lastSyncSig = sig
      if (st.phase === 'COMPLETE' || st.phase === 'FAILED') saveNightState(night, storage)
      emit(false)
    }
    return st
  }

  function allStop() {
    allStoppedLocal = true
    if (!engine) {
      emit(true)
      return {ok: true, preRun: true}
    }
    const res = send(SOLO_PLAYER_ID, 'allStop')
    lastResult = res
    refreshSnapshot()
    emit(true)
    return res
  }

  function resume() {
    if (!engine) {
      allStoppedLocal = false
      emit(true)
      return {ok: true, preRun: true}
    }
    const res = send(SOLO_PLAYER_ID, 'resume')
    if (res.ok || res.error?.code === 'NOT_STOPPED') {
      allStoppedLocal = false
    }
    lastResult = res
    refreshSnapshot()
    emit(true)
    return res
  }

  function performAction(action) {
    if (!engine || !action?.cmd?.type) return {ok: false, error: {code: 'INVALID_ACTION', message: 'Invalid action'}}
    const {type, ...extra} = action.cmd
    if (type === '__uiLampCycle') {
      const snap = refreshSnapshot()
      const wish = snap?.haunt?.wish
      const lists = extractLampSlotWords(wish)
      const slot = Number(extra.slot)
      if (Number.isInteger(slot) && slot >= 0 && slot < lists.length && lists[slot].length > 0) {
        const cur = computeSafeLampWords(wish, snap?.you?.notebook?.traps || [], lampWordChoices)
        const traps = new Set((snap?.you?.notebook?.traps || []).filter(t => Number(t?.slot) === slot).map(t => t.word))
        const safe = lists[slot].filter(w => !traps.has(w))
        const pool = safe.length > 0 ? safe : lists[slot]
        const idx = pool.indexOf(cur[slot])
        if (!Array.isArray(lampWordChoices)) lampWordChoices = cur.slice()
        lampWordChoices[slot] = pool[(idx + 1) % pool.length]
        emit(true)
        return {ok: true, slot, word: lampWordChoices[slot]}
      }
      return {ok: false, error: {code: 'INVALID_SLOT', message: 'No wish word slot'}}
    }
    if (type === 'start') return completePrep()
    const res = send(SOLO_PLAYER_ID, type, extra)
    lastResult = res
    refreshSnapshot()
    saveNightState(night, storage)
    emit(true)
    return res
  }

  function strike(targetId = null) {
    const snap = refreshSnapshot()
    const targets = snap?.you?.strikeTargets || snap?.haunt?.strikeTargets || []
    const chosen = targetId || targets[targets.length - 1] || 'boss'
    const bossCmd = BOSS_HIT_CMD[activeHauntType]
    if (chosen === 'boss' && bossCmd) {
      return sendSolo(bossCmd, {targetId: 'boss', ...(activeHauntType === 'minotaur' ? {amount: 50} : {})})
    }
    let res = sendSolo('strike', {targetId: chosen})
    if (!res.ok && bossCmd) {
      res = sendSolo(bossCmd, {targetId: chosen, ...(activeHauntType === 'minotaur' ? {amount: 50} : {})})
    }
    return res
  }

  function interactObjective() {
    const snap = refreshSnapshot()
    const actions = getContextualActions(activeHauntType, snap, SOLO_PLAYER_ID, {lampWords: lampWordChoices})
    const preferred = actions.find(a => a.primary && a.cmd?.type !== 'sidestep' && a.cmd?.type !== '__uiLampCycle')
      || actions.find(a => a.cmd?.type === 'pickup' || a.cmd?.type === 'pickupItem' || a.cmd?.type === 'deliver')
    if (preferred) return performAction(preferred)

    const ph = getPhase()
    if (ph.startsWith('BREATHER')) return sendSolo('skipBreather')
    const lying = snap?.you?.bag?.here || []
    if (lying.length) return sendSolo('bagTake', {foundId: lying[0].id})
    const myNode = snap?.you?.nodeId || currentNodeId
    const closed = (snap?.you?.bag?.boxes || []).find(b => b.state === 'UNOPENED' && b.nodeId === myNode)
    if (closed) return sendSolo('bagOpen', {boxId: closed.id})
    if (actions.length) return performAction(actions[0])
    return sendSolo('strike', {targetId: (snap?.you?.strikeTargets || [])[0] || 'boss'})
  }

  function setCard(partial) {
    if (!partial || typeof partial !== 'object') return card
    const nextBelief = partial.beliefId || card.beliefId
    const beliefChanged = nextBelief !== card.beliefId
    let starterItemId = partial.starterItemId !== undefined
      ? partial.starterItemId
      : (Array.isArray(partial.starterItemIds) ? partial.starterItemIds[0] : card.starterItemId)
    if (beliefChanged || !starterItemId || imports.bagItems?.[starterItemId]?.belief !== nextBelief) {
      starterItemId = firstStarterForBelief(imports, nextBelief)
    }
    card = {
      ...card,
      ...partial,
      beliefId: nextBelief,
      starterItemId,
      starterItemIds: starterItemId ? [starterItemId] : [],
    }
    saveCardLook(card, storage)
    if (engine && ['LOBBY', 'PREP'].includes(getPhase())) {
      applyOfficialLoadout()
      refreshSnapshot()
    }
    emit(true)
    return card
  }

  function nightKid(on) {
    night.kid = Boolean(on)
    let res = {ok: true, kid: night.kid}
    if (engine) {
      res = engine.hostNight ? engine.hostNight('kid', night.kid) : send(SOLO_PLAYER_ID, 'nightKid', {on: night.kid})
      lastResult = res
      refreshSnapshot()
    }
    saveNightState(night, storage)
    emit(true)
    return res
  }

  function nextFloor({hauntType = 'auto', seed = null} = {}) {
    return startRun({hauntType, seed, kidMode: night.kid, gameType: activeGameType})
  }

  function resetRun({hauntType = null, seed = null} = {}) {
    return startRun({
      hauntType: hauntType || activeHauntType || 'auto',
      seed,
      kidMode: night.kid,
      gameType: activeGameType,
    })
  }

  function getState() {
    const snap = lastSnapshot
    const ph = getPhase()
    const you = snap?.you || {}
    const bag = you.bag || null
    const hauntMeta = imports.bagData?.haunts?.[activeHauntType] || null
    const beliefMeta = imports.rosterMeta?.beliefs?.find(b => b.id === card.beliefId) || null
    const profMeta = imports.rosterMeta?.professions?.find(p => p.id === card.professionId) || null
    const {monsterNode, monsterPresent} = extractBossState(activeHauntType, snap)
    const enemies = extractEnemies(snap)
    const round = ph === 'R1' ? 1 : ph === 'R2' ? 2 : ph === 'R3' ? 3 : ph === 'BREATHER_1' ? 1 : ph === 'BREATHER_2' ? 2 : 0
    return {
      runNumber,
      hauntType: activeHauntType,
      hauntName: hauntMeta?.name || activeHauntType || 'None',
      hauntWin: hauntMeta?.win || 'Survive and complete all 3 rounds.',
      hauntDanger: hauntMeta?.danger || 'Stay alert in the dark.',
      seed: activeSeed,
      phase: ph,
      round,
      hp: Number.isFinite(you.hp) ? you.hp : 100,
      maxHp: 100,
      sanity: Number.isFinite(bag?.sanity) ? bag.sanity : 100,
      maxSanity: Number.isFinite(bag?.sanityMax) ? bag.sanityMax : 100,
      coins: Number.isFinite(you.night?.coins) ? you.night.coins : (you.coins ?? 0),
      xp: you.night?.xp ?? 0,
      rank: you.night?.rank ?? 1,
      nodeId: you.nodeId || currentNodeId,
      monsterNode,
      monsterPresent,
      enemies,
      strikeTargets: you.strikeTargets || snap?.haunt?.strikeTargets || [],
      bag,
      shop: snap?.haunt?.shop || null,
      effects: bag?.effects || [],
      notes: bag?.notes || [],
      cues: bag?.cues || [],
      boxes: bag?.boxes || [],
      found: bag?.here || [],
      phrase: bag?.phrase || null,
      job: bag?.job || null,
      contextualActions: getContextualActions(activeHauntType, snap, SOLO_PLAYER_ID, {lampWords: lampWordChoices}),
      virtualAllies: virtualAllies.slice(),
      allStopped: allStoppedLocal || ph === 'STOPPED',
      kidMode: Boolean(night.kid),
      played: (night.played || []).slice(),
      hauntsCleared: night.haunts || 0,
      recap: you.night?.recap || snap?.night?.recap || null,
      gameType: activeGameType,
      card: {...card, starterItemIds: card.starterItemIds.slice()},
      beliefName: beliefMeta?.name || card.beliefId,
      professionName: profMeta?.name || card.professionId,
      nodes: BASEMENT_NODES,
      lastResult,
      nowMs,
      snapshot: snap,
    }
  }

  function emit(force = false) {
    const st = getState()
    if (force) {
      const enemySig = (st.enemies || []).map(e => `${e.id}@${e.nodeId}`).join(',')
      lastSyncSig = `${st.phase}|${st.nodeId}|${st.monsterPresent ? 1 : 0}:${st.monsterNode || ''}|${enemySig}|${st.kidMode}|${st.allStopped}|${(st.boxes || []).map(b => b.state).join(',')}`
    }
    onChange?.(st)
  }

  return {
    get engine() { return engine },
    get night() { return night },
    get card() { return card },
    getState,
    startRun,
    quickStartRound: completePrep,
    completePrep,
    step,
    performAction,
    moveTo: nodeId => sendSolo('move', {toNodeId: nodeId}),
    begin: () => sendSolo('begin'),
    start: () => sendSolo('start'),
    bagHold: itemId => sendSolo('bagHold', {itemId}),
    bagUse: (itemId, targetId) => sendSolo('bagUse', {itemId, ...(targetId ? {targetId} : {})}),
    bagOpen: boxId => sendSolo('bagOpen', {boxId}),
    bagTake: foundId => sendSolo('bagTake', {foundId}),
    bagDrop: itemId => sendSolo('bagDrop', {itemId}),
    bagSay: () => sendSolo('bagSay'),
    bagJob: targetId => sendSolo('bagJob', targetId ? {targetId} : {}),
    bagHack: () => sendSolo('bagHack'),
    shopBuy: itemId => sendSolo('shopBuy', {itemId}),
    useItem: (itemId, targetId) => sendSolo('useItem', {itemId, ...(targetId ? {targetId} : {})}),
    strike,
    sidestep: (direction = 'left') => sendSolo('sidestep', {direction}),
    interactObjective,
    skipBreather: () => sendSolo('skipBreather'),
    allStop,
    resume,
    nightKid,
    nextFloor,
    resetRun,
    setCard,
    dispatchRaw: sendSolo,
  }
}
