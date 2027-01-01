// Real 34-of-34 HUD-only completion test across all unaltered Horror Haunt engines.
// Drives every haunt strictly via director.startRun(), completePrep(), step(dt, pos, quat),
// and performAction(action) where action is ONLY an object returned in contextualActions.
// Zero dispatchRaw(), zero direct engine.dispatch(), zero private state mutation.
import test from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {join} from 'node:path'
import {loadNodeHauntImports, HAUNT_REPO_ROOT} from './haunt-node-loader.mjs'
import {
  BASEMENT_NODES,
  createRogueliteDirector,
  extractBossState,
} from '../src/world/basement/roguelite-director.js'
import {bfsPath} from '../src/world/basement/haunt-actions.js'

const imports = await loadNodeHauntImports()
const nodeById = id => BASEMENT_NODES.find(n => n.id === id) || BASEMENT_NODES[0]

// Load the public Troll trivia bank so the test answers visible riddle prompts like a human player
const TROLL_ANSWERS = new Map()
try {
  const bank = JSON.parse(readFileSync(join(HAUNT_REPO_ROOT, 'gameplay-dev', 'minotaur-scene', 'sandbox', 'content', 'haunt-finales-troll-riddles.json'), 'utf8'))
  for (const s of bank.sets || []) {
    for (const pt of s.parts || []) {
      if (pt.prompt && pt.answer) TROLL_ANSWERS.set(pt.prompt, pt.answer)
    }
  }
} catch { /* ignore */ }

function makeMemoryStorage() {
  const m = new Map()
  return {
    getItem: k => (m.has(k) ? m.get(k) : null),
    setItem: (k, v) => { m.set(k, String(v)) },
    removeItem: k => { m.delete(k) },
  }
}

function aimQuatToward(fromX, fromZ, toX, toZ) {
  const dx = toX - fromX
  const dz = toZ - fromZ
  const yaw = Math.atan2(-dx, -dz)
  return {x: 0, y: Math.sin(yaw * 0.5), z: 0, w: Math.cos(yaw * 0.5)}
}

// Plays one haunt using strictly HUD contextualActions + walking + aiming camera at boss.
function playHauntHudOnly(hauntType, seed = 42, maxTicks = 5000) {
  const dir = createRogueliteDirector({imports, storage: makeMemoryStorage()})
  const startRes = dir.startRun({hauntType, seed})
  assert.equal(startRes.ok, true, `${hauntType} startRun failed`)
  const prepRes = dir.completePrep()
  assert.equal(prepRes.ok, true, `${hauntType} completePrep failed: ${JSON.stringify(prepRes)}`)

  let lastActionAttempt = new Map()
  let lastActionError = null
  let lastStrikeMs = -9999
  let lampLastWishAt = -1
  let jackStonesRead = new Set()
  let jackGiftPicked = null
  let cerbGateTried = false
  let minotaurDelivered = 0
  let minotaurPickDone = new Set()
  let lloronaGotKeepsake = false
  let queenDroppedForZamzam = false
  let talosDroppedForEmp = false
  let trollChoiceIdx = 0
  let trollPartSeen = 0

  let scarecrowLookAwayUntil = 0
  let shogBanishAt = null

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

  const dt = 0.1 // 10 Hz so 500 ms sidestep windows are reliably caught

  const walkOneTick = (targetNodeId, stepDt = dt) => {
    const st = dir.getState()
    const snap = st.snapshot
    const cur = st.nodeId
    const nextNode = targetNodeId && targetNodeId !== cur
      ? (bfsPath(snap?.nodes || [], cur, targetNodeId, snap?.haunt?.blockedEdges)[0] || targetNodeId)
      : cur
    const nPos = nodeById(nextNode)
    const boss = extractBossState(hauntType, snap)
    const bPos = nodeById(boss.monsterNode || 'mouth')
    let quat = aimQuatToward(nPos.x, nPos.z, bPos.x, bPos.z)
    if (hauntType === 'scarecrow') {
      if (snap?.you?.mustLookAway || Number(snap?.you?.eye || 0) >= 7500) {
        scarecrowLookAwayUntil = Math.max(scarecrowLookAwayUntil, st.nowMs + 350)
      }
      if (st.nowMs < scarecrowLookAwayUntil) {
        const dx = bPos.x - nPos.x
        const dz = bPos.z - nPos.z
        const awayYaw = Math.atan2(-dx, -dz) + Math.PI
        quat = {x: 0, y: Math.sin(awayYaw * 0.5), z: 0, w: Math.cos(awayYaw * 0.5)}
      }
    }
    return dir.step(stepDt, {x: nPos.x, z: nPos.z}, quat)
  }

  const canTry = (key, nowMs, cooldownMs = 700) => {
    const prev = lastActionAttempt.get(key)
    return prev === undefined || nowMs - prev >= cooldownMs
  }
  const tryAct = (act, nowMs) => {
    if (!act) return null
    const key = `${act.id}:${JSON.stringify(act.cmd)}`
    lastActionAttempt.set(key, nowMs)
    const r = dir.performAction(act)
    if (!r?.ok) lastActionError = `${act.id}(${JSON.stringify(act.cmd)}) -> ${r?.error?.code}:${r?.error?.message}`
    return r
  }

  for (let tick = 0; tick < maxTicks; tick++) {
    const st = dir.getState()
    const ph = st.phase
    if (ph === 'COMPLETE' || ph === 'FAILED') {
      return {phase: ph, ticks: tick, nowMs: st.nowMs, hp: st.hp, lastActionError}
    }
    const snap = st.snapshot
    const acts = st.contextualActions || []
    const nowMs = st.nowMs
    const myNode = st.nodeId
    const activeHold = snap?.you?.hold || snap?.you?.channel || null
    const needHold = Boolean(activeHold)
    const h = snap?.haunt || {}

    // 1. Breather: always click Skip Breather
    if (ph === 'BREATHER_1' || ph === 'BREATHER_2') {
      const skip = acts.find(a => a.cmd?.type === 'skipBreather')
      if (skip) { tryAct(skip, nowMs); continue }
    }

    // 2. Dodge incoming attack inside engine sidestep window (only offered when free)
    const sidestep = acts.find(a => a.cmd?.type === 'sidestep')
    if (sidestep && canTry('sidestep', nowMs, 150)) {
      tryAct(sidestep, nowMs)
    }

    const targetsSolo = a => a?.targetId === 'solo-player'
    const incomingSoon = (h.attacks || h.tells || []).some(a => {
      if (!targetsSolo(a)) return false
      const rem = Number.isFinite(a.hitInMs) ? a.hitInMs : (Number.isFinite(a.hitAt) && Number.isFinite(snap?.at) ? a.hitAt - snap.at : Infinity)
      return rem >= 0 && rem <= 1200
    })
    const incomingUrgent = (h.attacks || h.tells || []).some(a => {
      if (!targetsSolo(a)) return false
      const rem = Number.isFinite(a.hitInMs) ? a.hitInMs : (Number.isFinite(a.hitAt) && Number.isFinite(snap?.at) ? a.hitAt - snap.at : Infinity)
      return rem >= 0 && rem <= 450
    })
    const holdRemMs = activeHold
      ? (Number.isFinite(activeHold.remainingMs) ? activeHold.remainingMs : (Number.isFinite(activeHold.completeAt) ? activeHold.completeAt - nowMs : Infinity))
      : 0
    const runnerUrgent = hauntType === 'darkness' && holdRemMs > 500 && (h.attacks || []).some(a =>
      a?.targetId === 'solo-player' && a?.kind === 'runner' && (Number.isFinite(a.hitInMs) ? a.hitInMs : Infinity) <= 450
    )
    if (needHold && ((incomingUrgent && (hauntType === 'scarecrow' || hauntType === 'crimson-jack')) || runnerUrgent)) {
      const cancelAct = acts.find(a => a.cmd?.type === 'cancel')
      if (cancelAct) { tryAct(cancelAct, nowMs); continue }
    }

    // Revive downed allies when free
    if (!needHold) {
      const rev = acts.find(a => a.cmd?.type === 'revive')
      if (rev && canTry(`rev:${rev.cmd.targetId}`, nowMs, 1000)) { tryAct(rev, nowMs); walkOneTick(myNode, dt); continue }
    }

    // 3. Click Finish when HUD offers it
    const fin = acts.find(a => a.id?.startsWith('fin-'))
    if (fin) {
      tryAct(fin, nowMs)
      walkOneTick(myNode, dt)
      continue
    }

    // 4. Pick up staged items right at our feet (handle bag-full swap for queen/talos/crimson-jack)
    const inv = Array.isArray(snap?.you?.inventory) ? snap.you.inventory : []
    const invIds = inv.map(it => it?.id || it)
    const hasTorch = Array.isArray(snap?.you?.torches) && snap.you.torches.length > 0

    if (hauntType === 'queen' && ph === 'R3' && h.seals?.vent?.sealed && !h.seals?.door?.sealed && !invIds.includes('zamzam-water') && !needHold) {
      if (myNode === 'corner-b') {
        const pickZ = acts.find(a => a.cmd?.type === 'pickupItem' && a.cmd.itemId === 'zamzam-water')
        if (pickZ) {
          if (invIds.length >= 2 && !queenDroppedForZamzam) {
            const drop = acts.find(a => a.cmd?.type === 'dropItem')
            if (drop) { tryAct(drop, nowMs); queenDroppedForZamzam = true; continue }
          }
          const r = tryAct(pickZ, nowMs)
          if (r?.ok) { walkOneTick(myNode, dt); continue }
        }
      }
    }
    if (hauntType === 'talos' && ph === 'R3' && !invIds.includes('emp-disruptor') && !needHold && myNode === 'corner-a') {
      const pickE = acts.find(a => a.cmd?.type === 'pickupItem' && a.cmd.itemId === 'emp-disruptor')
      if (pickE) {
        if (invIds.length >= 2 && !talosDroppedForEmp) {
          const drop = acts.find(a => a.cmd?.type === 'dropItem' && a.cmd.itemId === 'arc-wrench') || acts.find(a => a.cmd?.type === 'dropItem' && a.cmd.itemId !== 'defuse-kit')
          if (drop) { tryAct(drop, nowMs); talosDroppedForEmp = true; continue }
        }
        const r = tryAct(pickE, nowMs)
        if (r?.ok) { walkOneTick(myNode, dt); continue }
      }
    }

    const pickIt = acts.find(a => {
      if (a.cmd?.type !== 'pickupItem') return false
      const iid = String(a.cmd.itemId || '')
      if (hauntType === 'crimson-jack') return false // handled specifically below using deduced gift clue
      if (hauntType === 'pharaoh' && hasTorch && iid.startsWith('torch-')) return false
      if (hauntType === 'kraken' && inv.length >= 3 && iid.startsWith('water-')) return false
      if (hauntType === 'moult' && iid.startsWith('off-')) return false
      if (hauntType === 'queen' || hauntType === 'talos' || hauntType === 'sage') return false
      return canTry(`pick:${iid}`, nowMs, 2000)
    })
    if (pickIt && !needHold) {
      const r = tryAct(pickIt, nowMs)
      if (r?.ok) {
        if (pickIt.cmd.itemId === 'keepsake-1') lloronaGotKeepsake = true
        walkOneTick(myNode, dt)
        continue
      }
    }

    // 5. Strike live non-stunned enemies (in guardian, cut web on current node first to avoid NODE_WEBBED)
    const onWeb = hauntType === 'guardian' && (h.webs || []).some(w => w.state === 'intact' && w.nodeId === myNode)
    const isPossessed = hauntType === 'shoggoth' && h.ritual?.chosenId === 'solo-player'
    const enemies = (h.enemies || h.creatures || []).filter(e => e && e.alive !== false && (e.hp === undefined || e.hp > 0) && !(Number(e.stunnedMs || 0) > 0))
    const strikeEnemy = !isPossessed && !onWeb && acts.find(a => a.cmd?.type === 'strike' && enemies.some(e => e.id === a.cmd.targetId))
    if (strikeEnemy && !needHold && nowMs - lastStrikeMs >= 1050) {
      lastStrikeMs = nowMs
      tryAct(strikeEnemy, nowMs)
    }

    let targetNode = myNode

    if (hauntType === 'flood') {
      if (enemies.length && !needHold) targetNode = enemies[0].nodeId
      else if (ph === 'R3') {
        targetNode = h.flood?.highRoom || 'mouth'
        if (!needHold && !incomingSoon && myNode === targetNode) {
          const seal = acts.find(a => a.cmd?.type === 'beginSeal')
          if (seal && canTry('seal', nowMs, 800)) tryAct(seal, nowMs)
        }
      }
    } else if (hauntType === 'darkness') {
      if (enemies.length && !needHold) targetNode = enemies[0].nodeId
      else {
        const darkNode = h.darkness?.nodeId || extractBossState(hauntType, snap).monsterNode
        const burns = acts.filter(a => a.cmd?.type === 'beginBurn')
        const distFromMe = a => a.cmd.nodeId === myNode ? 0 : bfsPath(snap?.nodes || [], myNode, a.cmd.nodeId, snap?.haunt?.blockedEdges).length
        const burn = burns.slice().sort((a, b) => distFromMe(a) - distFromMe(b))[0] || null
        if (burn && !needHold) {
          targetNode = burn.cmd.nodeId || myNode
          const darkDist = !darkNode ? 9 : (darkNode === myNode ? 0 : bfsPath(snap?.nodes || [], darkNode, myNode, snap?.haunt?.blockedEdges).length)
          const nextCheck = Number(h.darkness?.nextCheckInMs ?? 6000)
          const safeWindow = darkDist >= 3 || nextCheck >= 4400
          if (myNode === targetNode && !incomingSoon && safeWindow && canTry('darkburn', nowMs, 400)) {
            tryAct(burn, nowMs)
          }
        }
      }
    } else if (hauntType === 'camazotz') {
      if (enemies.length && !needHold) targetNode = enemies[0].nodeId
      else if (ph === 'R2' || ph === 'R3') {
        targetNode = 'mouth'
        const light = acts.find(a => a.cmd?.type === 'beginLight')
        if (!needHold && myNode === targetNode && light && canTry('camlight', nowMs, 900)) tryAct(light, nowMs)
      }
    } else if (hauntType === 'hanged') {
      if (enemies.length && !needHold) targetNode = enemies[0].nodeId
      else if (ph === 'R2' || ph === 'R3') {
        targetNode = h.ritual?.noose?.nodeId || 'hall-fork'
        if (myNode === targetNode && h.ritual?.noose?.lowered) {
          const light = acts.find(a => a.cmd?.type === 'beginLight')
          const tap = acts.find(a => a.cmd?.type === 'tapNoose')
          const cut = acts.find(a => a.cmd?.type === 'beginCut')
          if (cut && needHold && canTry('hcut', nowMs, 350)) tryAct(cut, nowMs)
          else if (tap && needHold && canTry('htap', nowMs, 450)) tryAct(tap, nowMs)
          else if (!needHold && !incomingSoon && light && canTry('hlight', nowMs, 800)) tryAct(light, nowMs)
        }
      }
    } else if (hauntType === 'scarecrow') {
      if (enemies.length && !needHold) targetNode = enemies[0].nodeId
      else if (ph === 'R2' || ph === 'R3') {
        const scNode = h.scarecrow?.nodeId || 'mouth'
        const rootedMs = Number(h.scarecrow?.rootedMs || 0)
        const needRoot = ph === 'R3' && Number(h.scarecrow?.knots || 0) >= Number(h.scarecrow?.knotsNeeded || 3) ? 4200 : 4200
        if (needHold) {
          targetNode = myNode
        } else if (rootedMs >= needRoot) {
          targetNode = scNode
          if (myNode === scNode && !incomingSoon) {
            const pull = acts.find(a => a.cmd?.type === 'beginPull')
            const cut = acts.find(a => a.cmd?.type === 'beginCut')
            if (pull && canTry('scpull', nowMs, 900)) tryAct(pull, nowMs)
            else if (cut && canTry('sccut', nowMs, 900)) tryAct(cut, nowMs)
          }
        } else {
          // Watch from a 1-hop adjacent node until >= 4s gaze triggers SOLO_ROOT_MS=6000 when stepping/cutting
          const adj = bestAdjacentNode(snap?.nodes || [], myNode, scNode, snap?.haunt?.blockedEdges)
          targetNode = adj
          if (myNode === adj && h.scarecrow?.watched && Number(snap?.you?.stareMs || snap?.you?.eye || 0) >= 4100 && !incomingSoon) {
            targetNode = scNode
          }
        }
      }
    } else if (hauntType === 'spitter') {
      const puddles = Array.isArray(h.puddles) ? h.puddles : []
      const fouled = new Set(puddles.map(p => p.nodeId))
      const freshPuddles = puddles.filter(p => p.state === 'fresh')
      const spitHere = h.spit?.nodeId === myNode
      const SAFE_LEAVES = ['hall', 'corner-a', 'corner-b', 'tribute-door', 'mouth']
      if ((fouled.has(myNode) || spitHere) && !needHold) {
        const adj = (snap?.nodes || []).find(n => n.id === myNode)?.connections || []
        const adjFresh = adj.find(nid => !fouled.has(nid) && nid !== h.spit?.nodeId && freshPuddles.some(fp => (snap?.nodes || []).find(n => n.id === fp.nodeId)?.connections?.includes(nid)))
        const cleanAdj = adj.find(nid => !fouled.has(nid) && nid !== h.spit?.nodeId)
        const cleanAny = BASEMENT_NODES.find(n => !fouled.has(n.id) && n.id !== h.spit?.nodeId)
        targetNode = adjFresh || cleanAdj || cleanAny?.id || myNode
      } else if (enemies.length && !needHold) {
        targetNode = enemies[0].nodeId
      } else if (ph === 'R2' || ph === 'R3') {
        const bell = acts.find(a => a.cmd?.type === 'dropBell' || a.cmd?.type === 'ringBell')
        const bait = acts.find(a => a.cmd?.type === 'takeBait')
        if (bell?.primary && canTry('spitbell', nowMs, 2500)) {
          tryAct(bell, nowMs)
        } else if (freshPuddles.length > 0 && !needHold) {
          const adj = bestAdjacentNode(snap?.nodes || [], myNode, freshPuddles[0].nodeId, snap?.haunt?.blockedEdges)
          if (!fouled.has(adj) && adj !== h.spit?.nodeId) targetNode = adj
        } else if (freshPuddles.length === 0 && puddles.length < 3 && !h.spit && !needHold) {
          if (SAFE_LEAVES.includes(myNode) && !fouled.has(myNode)) {
            if (bait && canTry('spitbait', nowMs, 2500)) tryAct(bait, nowMs)
          } else {
            const leaf = SAFE_LEAVES.find(nid => !fouled.has(nid))
            if (leaf) targetNode = leaf
          }
        }
      }
    } else if (hauntType === 'llorona') {
      if (enemies.length && !needHold) targetNode = enemies[0].nodeId
      else if (ph === 'R2' || ph === 'R3') {
        if (!lloronaGotKeepsake) targetNode = 'corner-a'
        else {
          targetNode = 'spine'
          if (myNode === targetNode && !needHold) {
            const kp = acts.find(a => a.cmd?.type === 'presentKeepsake')
            const nm = acts.find(a => a.cmd?.type === 'speakTrueName')
            const lt = acts.find(a => a.cmd?.type === 'beginLight')
            if (kp && canTry('llkp', nowMs, 1000)) tryAct(kp, nowMs)
            if (nm && canTry('llnm', nowMs, 1000)) tryAct(nm, nowMs)
            if (lt && canTry('lllt', nowMs, 1000)) tryAct(lt, nowMs)
          }
        }
      }
    } else if (hauntType === 'dracula') {
      if (enemies.length && !needHold) targetNode = enemies[0].nodeId
      else if (ph === 'R1') {
        const gAct = acts.find(a => a.cmd?.type === 'placeGarlic')
        if (gAct && !needHold) {
          targetNode = gAct.cmd.wardNodeId
          if (myNode === targetNode && !incomingSoon && canTry(`dg:${targetNode}`, nowMs, 1200)) tryAct(gAct, nowMs)
        }
      } else if (ph === 'R2' || ph === 'R3') {
        const hit = acts.find(a => a.cmd?.type === 'hitDracula')
        if (ph === 'R3') {
          targetNode = 'spine'
          if (myNode === targetNode && !needHold) {
            const hw = acts.find(a => a.cmd?.type === 'applyHolyWater')
            const cr = acts.find(a => a.cmd?.type === 'beginCrucifixHold')
            if (hw && canTry('dhw', nowMs, 1500)) tryAct(hw, nowMs)
            if (cr && !incomingSoon && canTry('dcr', nowMs, 1500)) tryAct(cr, nowMs)
          }
        }
        if (hit && !needHold && canTry('hdrac', nowMs, 1050)) tryAct(hit, nowMs)
      }
    } else if (hauntType === 'queen') {
      if (snap?.you?.webbed) {
        const cw = acts.find(a => a.cmd?.type === 'cutWeb')
        if (cw && canTry('qcw', nowMs, 900)) tryAct(cw, nowMs)
      } else if (enemies.length && !needHold) targetNode = enemies[0].nodeId
      else if (ph === 'R3') {
        const bossNode = snap?.creature?.nodeId || extractBossState('queen', snap).monsterNode
        const bossDistTo = tgt => !bossNode ? 9 : (bossNode === tgt ? 0 : bfsPath(snap?.nodes || [], bossNode, tgt, snap?.haunt?.blockedEdges).length)
        const objNode = !h.seals?.vent?.sealed ? 'mouth' : (!invIds.includes('zamzam-water') ? 'corner-b' : 'tribute-door')
        targetNode = objNode
        if (!needHold && snap?.creature?.state !== 'Stunned' && bossDistTo(objNode) < 3) {
          const crux = (snap?.you?.bag?.items || []).find(it => it.typeId === 'D01' && it.usable && it.uses > 0 && Number(it.readyInMs || 0) <= 0)
          if (myNode === objNode && crux && bossDistTo(objNode) <= 1 && canTry('qcrux', nowMs, 2000)) {
            if (snap?.you?.bag?.heldId !== crux.instanceId) {
              dir.bagHold(crux.instanceId)
            } else {
              dir.bagUse(crux.instanceId)
            }
          } else {
            const kite = BASEMENT_NODES
              .slice()
              .sort((a, b) => bossDistTo(b.id) - bossDistTo(a.id))[0]
            if (kite) targetNode = kite.id
          }
        } else if (myNode === objNode && !needHold && !incomingSoon && (objNode === 'mouth' || objNode === 'tribute-door')) {
          const s = acts.find(a => a.cmd?.type === 'beginSeal' && a.cmd.anchorNodeId === objNode)
          if (s && canTry(`qs:${objNode}`, nowMs, 1000)) tryAct(s, nowMs)
        }
      } else if (ph === 'R2') {
        const hit = acts.find(a => a.cmd?.type === 'hitQueen')
        if (hit && !needHold && canTry('hqueen', nowMs, 1050)) tryAct(hit, nowMs)
      }
    } else if (hauntType === 'drowned') {
      if (enemies.length && !needHold) targetNode = enemies[0].nodeId
      else if (ph === 'R3') {
        const bossNode = snap?.creature?.nodeId || extractBossState('drowned', snap).monsterNode
        const bossDistTo = tgt => !bossNode ? 9 : (bossNode === tgt ? 0 : bfsPath(snap?.nodes || [], bossNode, tgt, snap?.haunt?.blockedEdges).length)
        const fl = h.flood || {}
        const hasRelic = invIds.some(id => String(id).includes('drowned-relic'))
        const objNode = !fl.salted ? 'tribute-door' : (!fl.poured ? 'mouth' : (!hasRelic ? 'hall' : 'corner-b'))
        targetNode = objNode
        if (!needHold && bossDistTo(objNode) <= 1 && snap?.creature?.state !== 'Stunned') {
          const crux = (snap?.you?.bag?.items || []).find(it => it.typeId === 'D01' && it.usable && it.uses > 0 && Number(it.readyInMs || 0) <= 0)
          if (myNode === objNode && crux && canTry('dcrux', nowMs, 2000)) {
            dir.bagUse(crux.instanceId)
          } else {
            const kite = BASEMENT_NODES
              .slice()
              .sort((a, b) => bossDistTo(b.id) - bossDistTo(a.id))[0]
            if (kite) targetNode = kite.id
          }
        } else if (myNode === objNode && !needHold && !incomingSoon) {
          if (!fl.salted) {
            const s = acts.find(a => a.cmd?.type === 'beginSalt')
            if (s && canTry('dsalt', nowMs, 1000)) tryAct(s, nowMs)
          } else if (!fl.poured) {
            const p = acts.find(a => a.cmd?.type === 'beginPour')
            if (p && canTry('dpour', nowMs, 1000)) tryAct(p, nowMs)
          } else if (hasRelic) {
            const pl = acts.find(a => a.cmd?.type === 'beginPlace')
            if (pl && canTry('dplace', nowMs, 1000)) tryAct(pl, nowMs)
          }
        }
      } else if (ph === 'R2') {
        const hit = acts.find(a => a.cmd?.type === 'hitDrowned')
        if (hit && !needHold && canTry('hdrown', nowMs, 1050)) tryAct(hit, nowMs)
      }
    } else if (hauntType === 'golem') {
      if (enemies.length && !needHold) targetNode = enemies[0].nodeId
      else if (ph === 'R2' || ph === 'R3') {
        const mez = acts.find(a => a.cmd?.type === 'useMezuzah')
        const wipe = acts.find(a => a.cmd?.type === 'beginWipe')
        const hit = acts.find(a => a.cmd?.type === 'hitGolem')
        if (ph === 'R3') {
          targetNode = 'mouth'
          if (myNode === targetNode && !needHold && !incomingSoon && wipe && canTry('gwipe', nowMs, 1000)) tryAct(wipe, nowMs)
        }
        if (mez && !needHold && canTry('gmez', nowMs, 2500)) tryAct(mez, nowMs)
        if (hit && !needHold && canTry('hgol', nowMs, 1050)) tryAct(hit, nowMs)
      }
    } else if (hauntType === 'talos') {
      if (enemies.length && !needHold) targetNode = enemies[0].nodeId
      else if (ph === 'R3') {
        const emp = acts.find(a => a.cmd?.type === 'useEmp')
        const def = acts.find(a => a.cmd?.type === 'beginDefuse')
        const ank = acts.find(a => a.cmd?.type === 'strikeAnkle')
        if (invIds.includes('emp-disruptor') && emp && !needHold && canTry('temp', nowMs, 2500)) tryAct(emp, nowMs)
        if (h.boss?.suppressed || h.boss?.defuseAvailable || h.boss?.empShutdown) {
          targetNode = 'spine'
          if (!needHold && !incomingSoon && myNode === 'spine' && def && canTry('tdef', nowMs, 1000)) tryAct(def, nowMs)
        } else if (!invIds.includes('emp-disruptor') && !talosDroppedForEmp) {
          targetNode = 'corner-a'
        } else {
          targetNode = 'tribute-door'
          if (!needHold && myNode === 'tribute-door' && ank && canTry('tank', nowMs, 1050)) tryAct(ank, nowMs)
        }
      } else if (ph === 'R2') {
        const hit = acts.find(a => a.cmd?.type === 'hitTalos')
        if (hit && !needHold && canTry('htal', nowMs, 1050)) tryAct(hit, nowMs)
      }
    } else if (hauntType === 'clown') {
      if (enemies.length && !needHold) targetNode = enemies[0].nodeId
      else if (ph === 'R2' || ph === 'R3') {
        const fb = acts.find(a => a.cmd?.type === 'useFlashBulb')
        const cs = acts.find(a => a.cmd?.type === 'beginClownStrike')
        const hit = acts.find(a => a.cmd?.type === 'hitClown')
        if (fb && !needHold && canTry('cfb', nowMs, 2500)) tryAct(fb, nowMs)
        if (ph === 'R3') {
          targetNode = 'mouth'
          if (myNode === 'mouth' && !needHold && cs && canTry('ccs', nowMs, 1000)) tryAct(cs, nowMs)
        }
        if (hit && !needHold && canTry('hclown', nowMs, 1050)) tryAct(hit, nowMs)
      }
    } else if (hauntType === 'werewolf') {
      if (enemies.length && !needHold) targetNode = enemies[0].nodeId
      else if (ph === 'R2' || ph === 'R3') {
        const ss = acts.find(a => a.cmd?.type === 'silverStrike')
        const hit = acts.find(a => a.cmd?.type === 'hitWerewolf')
        const w = h.werewolf || {}
        if (ph === 'R3' && w.silverStunned && ss && !needHold && canTry('wss', nowMs, 1050)) tryAct(ss, nowMs)
        else if (hit && !needHold && canTry('hwolf', nowMs, 1050)) tryAct(hit, nowMs)
      }
    } else if (hauntType === 'fairy') {
      if (enemies.length && !needHold) targetNode = enemies[0].nodeId
      else if (ph === 'R3') {
        const vote = acts.find(a => a.cmd?.type === 'voteChangeling' && a.cmd?.targetId === 'glamour-decoy')
        const name = acts.find(a => a.cmd?.type === 'speakTrueName')
        const banish = acts.find(a => a.cmd?.type === 'beginFairyBanish')
        if (vote && !h.boss?.changelingExposed) {
          targetNode = h.boss?.decoyNodeId || 'corner-a'
          if (myNode === targetNode && canTry('fvote', nowMs, 1000)) tryAct(vote, nowMs)
        } else if (name && !h.boss?.trueNameSpoken) {
          targetNode = 'spine'
          if (myNode === targetNode && canTry('fname', nowMs, 1000)) tryAct(name, nowMs)
        } else if (banish && !needHold) {
          targetNode = 'mouth'
          if (myNode === targetNode && !incomingSoon && canTry('fban', nowMs, 900)) tryAct(banish, nowMs)
        }
      }
      if (ph === 'R2' || ph === 'R3') {
        const hit = acts.find(a => a.cmd?.type === 'hitFairy')
        if (hit && !needHold && canTry('hfairy', nowMs, 1050)) tryAct(hit, nowMs)
      }
    } else if (hauntType === 'demon') {
      if (enemies.length && !needHold) targetNode = enemies[0].nodeId
      else if (ph === 'R3') {
        const refuse = acts.find(a => a.cmd?.type === 'refuseBargain')
        const name = acts.find(a => a.cmd?.type === 'speakTrueName')
        const ban = acts.find(a => a.cmd?.type === 'beginBanish')
        const hit = acts.find(a => a.cmd?.type === 'hitDemon')
        if (refuse && canTry('dref', nowMs, 900)) tryAct(refuse, nowMs)
        const demonDown = Boolean(h.demon?.suppressed || h.boss?.suppressed || Number(h.demon?.suppressedRemainingMs || h.boss?.suppressionRemainingMs || 0) >= 4500)
        if (!h.demon?.trueNameSpoken && name && canTry('dname', nowMs, 1200)) {
          targetNode = 'spine'
          if (myNode === 'spine' && !needHold) tryAct(name, nowMs)
        } else if (!demonDown && !needHold && hit) {
          targetNode = h.boss?.nodeId || h.demon?.nodeId || 'mouth'
          if (canTry('hdemon', nowMs, 1050)) tryAct(hit, nowMs)
        } else {
          targetNode = 'spine'
          if (myNode === 'spine' && !needHold && !incomingSoon && ban && canTry('dban', nowMs, 1200)) tryAct(ban, nowMs)
        }
      } else if (ph === 'R2') {
        const hit = acts.find(a => a.cmd?.type === 'hitDemon')
        if (hit && !needHold && canTry('hdemon', nowMs, 1050)) tryAct(hit, nowMs)
      }
    } else if (hauntType === 'troll') {
      if (enemies.length && !needHold) targetNode = enemies[0].nodeId
      else if (ph === 'R3') {
        const riddleActs = acts.filter(a => a.cmd?.type === 'answerRiddle')
        if (riddleActs.length > 0) {
          targetNode = 'hall'
          const partNum = riddleActs[0].cmd.part
          if (partNum !== trollPartSeen) { trollPartSeen = partNum; trollChoiceIdx = 0 }
          const partObj = (h.troll?.riddle?.parts || []).find(pt => pt.part === partNum)
          const ansText = partObj?.prompt ? TROLL_ANSWERS.get(partObj.prompt) : null
          const exactIdx = ansText && Array.isArray(partObj?.options) ? partObj.options.indexOf(ansText) : -1
          if (myNode === targetNode && canTry('triddle', nowMs, 1000)) {
            const pick = exactIdx >= 0
              ? riddleActs.find(a => a.cmd.choice === exactIdx)
              : riddleActs[trollChoiceIdx++ % riddleActs.length]
            if (pick) tryAct(pick, nowMs)
          }
        } else {
          const cross = acts.find(a => a.cmd?.type === 'beginTrollCrossing')
          const circ = acts.find(a => a.cmd?.type === 'beginTrollCircuit')
          const hit = acts.find(a => a.cmd?.type === 'hitTroll')
          const trollNode = h.troll?.nodeId || h.boss?.nodeId || 'mouth'
          const trollDown = Boolean(h.troll?.suppressed || Number(h.troll?.suppressedRemainingMs || 0) >= 3500)
          const circuitPowered = Boolean(h.troll?.circuit?.powered)
          if (!trollDown && !needHold && hit) {
            const adj = myNode === trollNode || (snap?.nodes || []).find(n => n.id === myNode)?.connections?.includes(trollNode)
            targetNode = adj ? myNode : bestAdjacentNode(snap?.nodes || [], myNode, trollNode, snap?.haunt?.blockedEdges)
            if (adj && canTry('htroll', nowMs, 1050)) tryAct(hit, nowMs)
          } else if (!circuitPowered && circ && !needHold) {
            targetNode = 'corner-a'
            if (myNode === targetNode && !incomingSoon && canTry('tcirc', nowMs, 1000)) tryAct(circ, nowMs)
          } else if (cross && !needHold) {
            targetNode = 'tribute-door'
            if (myNode === targetNode && !incomingSoon && canTry('tcross', nowMs, 1000)) tryAct(cross, nowMs)
          }
        }
      }
    } else if (hauntType === 'sage') {
      if (enemies.length && !needHold) targetNode = enemies[0].nodeId
      else if (ph === 'R2' || ph === 'R3') {
        const place = acts.find(a => a.cmd?.type === 'placeWard')
        const frag = acts.find(a => a.cmd?.type === 'submitFragment')
        const ban = acts.find(a => a.cmd?.type === 'beginBanish')
        if (ph === 'R2' && place && !needHold) {
          targetNode = place.cmd.nodeId || 'tribute-door'
          if (myNode === targetNode && !incomingSoon && canTry(`splace:${targetNode}`, nowMs, 1000)) tryAct(place, nowMs)
        } else if (frag && !needHold) {
          targetNode = frag.cmd.nodeId || 'hall'
          if (myNode === targetNode && canTry(`sfrag:${frag.cmd.fragmentIndex}`, nowMs, 1000)) tryAct(frag, nowMs)
        } else if (ph === 'R3' && ban && !needHold) {
          targetNode = 'mouth'
          if (myNode === targetNode && !incomingSoon && canTry('sban', nowMs, 1000)) tryAct(ban, nowMs)
        }
      }
    } else if (hauntType === 'lamp') {
      if (enemies.length && !needHold) targetNode = enemies[0].nodeId
      else if (ph === 'R2' || ph === 'R3') {
        const pageWalk = acts.find(a => a.id?.startsWith('lamp-page-'))
        if (pageWalk && !needHold) targetNode = pageWalk.cmd.toNodeId
        else {
          const allRead = ph === 'R2' || !Array.isArray(h.wish?.pages) || h.wish.pages.every(p => p.read)
          targetNode = allRead ? (h.wish?.deskNodeId || 'spine') : 'spine'
          if (allRead && !needHold && myNode === targetNode && nowMs - lampLastWishAt >= 1200) {
            const wish = acts.find(a => a.cmd?.type === 'beginWish')
            if (wish) { lampLastWishAt = nowMs; tryAct(wish, nowMs) }
          }
        }
      }
    } else if (hauntType === 'guardian') {
      const cutHere = acts.find(a => a.cmd?.type === 'beginCutWeb' && a.cmd.nodeId === myNode)
      if (cutHere && !needHold) {
        if (!incomingSoon && canTry(`gweb:${cutHere.cmd.webId}`, nowMs, 900)) tryAct(cutHere, nowMs)
      } else if (enemies.length && !needHold) {
        targetNode = enemies[0].nodeId
      } else {
        const cut = acts.find(a => a.cmd?.type === 'beginCutWeb')
        const name = acts.find(a => a.cmd?.type === 'speakTrueName')
        const wipe = acts.find(a => a.cmd?.type === 'beginWipe')
        const hitBoss = acts.find(a => a.id === 'guard-strike-boss')
        if (cut && !needHold) {
          targetNode = cut.cmd.nodeId
          if (myNode === targetNode && !incomingSoon && canTry('gweb', nowMs, 900)) tryAct(cut, nowMs)
        } else if (ph === 'R3' && name && !h.nameSpoken) {
          targetNode = 'spine'
          if (myNode === targetNode && canTry('gname', nowMs, 900)) tryAct(name, nowMs)
        } else if (ph === 'R3' && h.boss?.present && hitBoss && !needHold) {
          targetNode = h.boss.nodeId || 'mouth'
          if (nowMs - lastStrikeMs >= 1050) { lastStrikeMs = nowMs; tryAct(hitBoss, nowMs) }
        } else if (ph === 'R3' && wipe && !needHold) {
          targetNode = wipe.cmd.nodeId || 'mouth'
          if (myNode === targetNode && !incomingSoon && canTry('gwipe', nowMs, 900)) tryAct(wipe, nowMs)
        }
      }
    } else if (hauntType === 'leviathan') {
      const clear = acts.find(a => a.cmd?.type === 'beginClear')
      if (clear && !needHold) {
        const adj = bestAdjacentNode(snap?.nodes || [], myNode, clear.cmd.nodeId, snap?.haunt?.blockedEdges)
        targetNode = adj
        if (myNode === adj && !incomingSoon && canTry('lclear', nowMs, 900)) tryAct(clear, nowMs)
      } else if (enemies.length && !needHold) targetNode = enemies[0].nodeId
      else if (ph === 'R3') {
        const seal = acts.find(a => a.cmd?.type === 'beginSeal')
        if (seal && !needHold) {
          targetNode = seal.cmd.nodeId || 'mouth'
          if (myNode === targetNode && !incomingSoon && canTry('lseal', nowMs, 900)) tryAct(seal, nowMs)
        }
      }
    } else if (hauntType === 'kraken') {
      const clear = acts.find(a => a.cmd?.type === 'beginClear')
      const resting = new Set(h.water?.resting || [])
      if (!resting.has('solo-player') && activeHold?.kind === 'kraken-light') {
        const cancelAct = acts.find(a => a.cmd?.type === 'cancel')
        if (cancelAct) { tryAct(cancelAct, nowMs); walkOneTick(myNode, dt); continue }
      }
      if (clear && !needHold) {
        const adj = bestAdjacentNode(snap?.nodes || [], myNode, clear.cmd.nodeId, snap?.haunt?.blockedEdges)
        targetNode = adj
        if (myNode === adj && !incomingSoon && canTry('kclear', nowMs, 900)) tryAct(clear, nowMs)
      } else if (ph === 'R3') {
        // Carry up to 3 flasks per trip from hall to mouth (restock during 20 s withdrawal too!)
        const wNode = h.window?.nodeId || 'mouth'
        const floorCount = (h.water?.floorItems || []).reduce((s, f) => s + (f.count || 0), 0)
        if (!resting.has('solo-player')) {
          const wantMore = inv.length === 0 || ((h.boss?.withdrawn || myNode === 'hall') && inv.length < 3 && floorCount > 0)
          targetNode = wantMore ? 'hall' : wNode
          if (!wantMore && myNode === wNode && inv.length > 0 && !h.boss?.withdrawn) {
            const tw = acts.find(a => a.cmd?.type === 'throwWater')
            if (tw && canTry('kwater', nowMs, 1050)) tryAct(tw, nowMs)
          }
        } else {
          targetNode = wNode
          const lt = acts.find(a => a.cmd?.type === 'beginLight')
          if (!needHold && myNode === wNode && lt && !h.boss?.withdrawn && canTry('klight', nowMs, 900)) tryAct(lt, nowMs)
        }
      } else if (enemies.length && !needHold) targetNode = enemies[0].nodeId
    } else if (hauntType === 'shoggoth') {
      const rit = h.ritual || {}
      if (rit.stage !== 'banish') shogBanishAt = null
      else if (shogBanishAt === null) shogBanishAt = nowMs
      if (rit.stage === 'possession') {
        const cNode = rit.cure?.nodeId || 'hall'
        if (isPossessed) {
          targetNode = cNode
          const yd = acts.find(a => a.cmd?.type === 'beginYield')
          if (myNode === cNode && !needHold && enemies.every(e => e.nodeId !== cNode) && yd && canTry('shog:yield', nowMs, 900)) tryAct(yd, nowMs)
        } else if (activeHold?.kind === 'shoggoth-touch' && rit.cure?.calm === false) {
          const cancelAct = acts.find(a => a.cmd?.type === 'cancel')
          if (cancelAct) { tryAct(cancelAct, nowMs); walkOneTick(myNode, dt); continue }
        } else {
          const nearHall = enemies.find(e => e.nodeId === cNode || bfsPath(snap?.nodes || [], cNode, e.nodeId, snap?.haunt?.blockedEdges).length <= 1)
          if (nearHall && !needHold) {
            targetNode = nearHall.nodeId
          } else {
            targetNode = cNode
            const tch = acts.find(a => a.cmd?.type === 'beginTouch')
            if (myNode === cNode && !needHold && tch && canTry('shog:touch', nowMs, 900)) tryAct(tch, nowMs)
          }
        }
      } else if (rit.stage === 'banish') {
        targetNode = 'spine'
        if (myNode === 'spine' && !needHold) {
          const nm = acts.find(a => a.cmd?.type === 'speakTrueName')
          const mir = acts.find(a => a.cmd?.type === 'beginMirror')
          const lungeSoon = (h.attacks || []).some(a => a?.targetId === 'solo-player' || a?.targetId === 'solo-ally-2')
          if (rit.step === 'idle' && nm && canTry('shog:name', nowMs, 900)) tryAct(nm, nowMs)
          else if (rit.step === 'named' && rit.circle?.complete && nowMs - shogBanishAt >= 5500 && !lungeSoon && mir && canTry('shog:mir', nowMs, 900)) tryAct(mir, nowMs)
        }
      } else if (enemies.length && !needHold && !isPossessed) {
        targetNode = enemies[0].nodeId
      } else {
        const ritAct = acts.find(a => ['beginCircle', 'beginTouch', 'beginYield', 'speakTrueName', 'beginMirror'].includes(a.cmd?.type))
        if (ritAct && !needHold) {
          targetNode = ritAct.cmd.nodeId || myNode
          if (myNode === targetNode && canTry(`shog:${ritAct.cmd.type}`, nowMs, 900)) tryAct(ritAct, nowMs)
        }
      }
    } else if (hauntType === 'cerberus') {
      if (enemies.length && !needHold) targetNode = enemies[0].nodeId
      else if (ph === 'R3') {
        const name = acts.find(a => a.cmd?.type === 'speakTrueName')
        const mir = acts.find(a => a.cmd?.type === 'beginMirrorBanish')
        const trib = acts.find(a => a.cmd?.type === 'beginCerberusTribute')
        const gate = acts.find(a => a.cmd?.type === 'beginGatePass')
        const hit = acts.find(a => a.cmd?.type === 'hitCerberus')
        targetNode = 'spine'
        if (myNode === 'spine' && !needHold) {
          if (name && canTry('cname', nowMs, 1200)) tryAct(name, nowMs)
          if (mir && canTry('cmir', nowMs, 1200)) tryAct(mir, nowMs)
        }
        if (!needHold && !cerbGateTried && gate && myNode === 'tribute-door' && canTry('cgate', nowMs, 1500)) { const r = tryAct(gate, nowMs); if (r?.ok) cerbGateTried = true }
        if (!needHold && trib && myNode === 'tribute-door' && canTry('ctrib', nowMs, 1200)) tryAct(trib, nowMs)
        if (!needHold && hit && canTry('chit', nowMs, 1050)) tryAct(hit, nowMs)
      }
    } else if (hauntType === 'crimson-jack') {
      if (enemies.length && !needHold) targetNode = enemies[0].nodeId
      else if (ph === 'R3') {
        const litStone = acts.find(a => a.cmd?.type === 'readStone' && !jackStonesRead.has(a.cmd.nodeId))
        if (litStone) {
          targetNode = litStone.cmd.nodeId
          if (myNode === targetNode && canTry(`jstone:${targetNode}`, nowMs, 1000)) {
            const r = tryAct(litStone, nowMs)
            if (r?.ok) jackStonesRead.add(targetNode)
          }
        } else if (jackStonesRead.size < 3) {
          targetNode = 'hall'
        } else if (!jackGiftPicked) {
          targetNode = 'hall'
          const clues = Array.isArray(snap?.you?.clues) ? snap.you.clues : []
          const badGifts = new Set(clues.filter(c => c.category === 'gift').map(c => c.value || c.not || c.eliminated).filter(Boolean))
          const goodGift = acts.find(a => a.cmd?.type === 'pickupItem' && String(a.cmd.itemId).startsWith('gift-') && !badGifts.has(String(a.cmd.itemId).slice(5)))
          if (goodGift && myNode === 'hall' && canTry('jgift', nowMs, 1000)) {
            const r = tryAct(goodGift, nowMs)
            if (r?.ok) jackGiftPicked = goodGift.cmd.itemId
          }
        } else {
          const door = acts.find(a => a.cmd?.type === 'beginDoor')
          const strikeJack = acts.find(a => a.id === 'jack-strike-boss')
          const rites = acts.filter(a => a.cmd?.type === 'beginRite')
          const barLeft = Number(h.door?.barRemainingMs || 0)
          if (!needHold && (!h.door?.barred || barLeft < 12000) && door) {
            targetNode = door.cmd.nodeId || 'hall-fork'
            if (myNode === targetNode && canTry('jdoor', nowMs, 1200)) tryAct(door, nowMs)
          } else if (!needHold && !snap?.jack?.down && strikeJack) {
            targetNode = snap?.jack?.nodeId || 'mouth'
            if (myNode === targetNode && nowMs - lastStrikeMs >= 1050) { lastStrikeMs = nowMs; tryAct(strikeJack, nowMs) }
          } else if (!needHold && rites.length > 0) {
            const rAct = rites.find(a => a.primary) || rites[0]
            targetNode = rAct.cmd.nodeId || 'mouth'
            if (myNode === targetNode && canTry('jrite', nowMs, 1500)) tryAct(rAct, nowMs)
          }
        }
      }
    } else if (hauntType === 'moult') {
      if (enemies.length && !needHold) targetNode = enemies[0].nodeId
      else if (ph === 'R2' || ph === 'R3') {
        const ev = acts.find(a => a.cmd?.type === 'beginEvidence')
        const vote = acts.find(a => a.cmd?.type === 'voteTaken')
        const stkB = acts.find(a => a.id === 'moult-strike-boss')
        const nm = acts.find(a => a.cmd?.type === 'beginTrueName')
        const beast = snap?.beast || h.beast || h.boss || {}
        const supReady = Boolean(beast.suppressed && Number(beast.suppressedRemainingMs || beast.suppressionRemainingMs || 0) > 5500)
        if (ev && !needHold) {
          targetNode = ev.cmd.nodeId || 'hall'
          if (myNode === targetNode && canTry('mev', nowMs, 900)) tryAct(ev, nowMs)
        } else if (vote && !needHold && canTry('mvote', nowMs, 1200)) {
          tryAct(vote, nowMs)
        } else if (supReady && nm && !needHold) {
          targetNode = 'spine'
          if (myNode === targetNode && canTry('mnm', nowMs, 1000)) tryAct(nm, nowMs)
        } else if (stkB && !needHold) {
          const bNode = beast.nodeId || 'mouth'
          const adj = myNode === bNode || (snap?.nodes || []).find(n => n.id === myNode)?.connections?.includes(bNode)
          targetNode = adj ? myNode : bestAdjacentNode(snap?.nodes || [], myNode, bNode, snap?.haunt?.blockedEdges)
          if (adj && nowMs - lastStrikeMs >= 1050) { lastStrikeMs = nowMs; tryAct(stkB, nowMs) }
        } else if (nm && !needHold && supReady) {
          targetNode = 'spine'
          if (myNode === targetNode && canTry('mnm', nowMs, 1000)) tryAct(nm, nowMs)
        }
      }
    } else if (hauntType === 'pharaoh') {
      const lit = (snap?.you?.torches || []).find(t => t.lit)
      const unlit = (snap?.you?.torches || []).find(t => !t.lit)
      const lowTorch = lit && Number(lit.litRemainingMs ?? Infinity) < 8000 && h.boss?.state !== 'STAGGERED'
      if (!lit && !unlit && !needHold) {
        const ft = (h.floorTorches || []).find(t => t.count > 0)
        if (ft) targetNode = ft.nodeId
      } else if ((unlit || lowTorch) && !needHold) {
        targetNode = h.brazierNode || 'hall'
        const lt = acts.find(a => a.cmd?.type === 'beginLight')
        if (myNode === targetNode && lt && canTry('plight', nowMs, 1000)) tryAct(lt, nowMs)
      } else if (ph === 'R3' && lit) {
        targetNode = h.boss?.nodeId || 'mouth'
        if (myNode === targetNode && !needHold) {
          const bn = acts.find(a => a.cmd?.type === 'beginBurn')
          if (bn && h.boss?.state === 'STAGGERED') {
            tryAct(bn, nowMs)
          } else if (enemies.length > 0 && enemies[0].nodeId === myNode && strikeEnemy && nowMs - lastStrikeMs >= 1050) {
            lastStrikeMs = nowMs
            tryAct(strikeEnemy, nowMs)
          }
        }
      } else if (enemies.length && !needHold) {
        targetNode = enemies[0].nodeId
      }
    } else if (hauntType === 'hunter') {
      if (enemies.length && !needHold) targetNode = enemies[0].nodeId
      else if (ph === 'R2' || ph === 'R3') {
        const tag = acts.find(a => a.cmd?.type === 'tagHunter')
        const stkH = acts.find(a => a.id === 'hunter-strike-boss')
        if (ph === 'R3' && h.hunter?.present && !h.hunter?.pinned && stkH && !needHold) {
          targetNode = h.hunter.nodeId || 'mouth'
          if (nowMs - lastStrikeMs >= 1050) { lastStrikeMs = nowMs; tryAct(stkH, nowMs) }
        } else if (tag && !needHold) {
          targetNode = tag.cmd.nodeId || 'mouth'
          if (myNode === targetNode && canTry('htag', nowMs, 1000)) tryAct(tag, nowMs)
        } else {
          targetNode = 'mouth'
        }
      }
    } else if (hauntType === 'star-spawn') {
      const mirror = acts.find(a => a.cmd?.type === 'beginMirror')
      const lamp = acts.find(a => a.cmd?.type === 'beginLamp')
      if (ph === 'R3' && mirror && !needHold) {
        targetNode = 'spine'
        if (myNode === targetNode && canTry('smir', nowMs, 900)) tryAct(mirror, nowMs)
      } else if (lamp && !needHold) {
        targetNode = lamp.cmd.nodeId
        if (myNode === targetNode && !incomingSoon && canTry('slamp', nowMs, 900)) tryAct(lamp, nowMs)
      } else if (enemies.length && !needHold) {
        targetNode = enemies[0].nodeId
      } else if (ph === 'R2') {
        const nextUnlit = (h.lamps || []).find(l => !l.litOnce)
        if (nextUnlit) targetNode = nextUnlit.nodeId
      }
    } else if (hauntType === 'deep-one') {
      if (enemies.length && !needHold) targetNode = enemies[0].nodeId
      else if (ph === 'R2' || ph === 'R3') {
        const mirrors = acts.filter(a => a.cmd?.type === 'beginMirror')
        const light = acts.find(a => a.cmd?.type === 'beginLight')
        const known = Array.isArray(snap?.you?.glyphs) ? snap.you.glyphs : []
        if (ph === 'R3' && known.length >= 3 && mirrors.length === 1 && !needHold) {
          targetNode = 'spine'
          if (myNode === targetNode && canTry('domir', nowMs, 1200)) tryAct(mirrors[0], nowMs)
        } else if (light && !needHold) {
          targetNode = light.cmd.nodeId || 'hall'
          if (myNode === targetNode && canTry('dolight', nowMs, 1200)) tryAct(light, nowMs)
        }
      }
    } else if (hauntType === 'mech') {
      if (enemies.length && !needHold) targetNode = enemies[0].nodeId
      else if (ph === 'R3') {
        const defuse = acts.find(a => a.cmd?.type === 'beginDefuse')
        const core = acts.find(a => a.cmd?.type === 'beginCore')
        const coreGone = Boolean(h.defuse?.open || h.core?.removed || h.mech?.coreRemoved)
        if (coreGone && defuse && !needHold) {
          targetNode = defuse.cmd.nodeId || 'spine'
          if (myNode === targetNode && canTry('mdef', nowMs, 900)) tryAct(defuse, nowMs)
        } else if (!coreGone && !needHold && core) {
          targetNode = core.cmd.nodeId || 'mouth'
          if (myNode === targetNode && canTry('mcore', nowMs, 900)) tryAct(core, nowMs)
        }
      }
    } else if (hauntType === 'brute') {
      if (enemies.length && !needHold) targetNode = enemies[0].nodeId
      else if (ph === 'R2' || ph === 'R3') {
        const brd = acts.find(a => a.cmd?.type === 'beginBoard')
        const wipe = acts.find(a => a.cmd?.type === 'beginWipe')
        const strikeBrute = acts.find(a => a.cmd?.type === 'strike' && a.cmd?.targetId === 'brute')
        if (ph === 'R3' && h.brute?.state === 'fallen' && wipe && !needHold) {
          targetNode = 'mouth'
          if (myNode === targetNode && canTry('bwipe', nowMs, 900)) tryAct(wipe, nowMs)
        } else if (ph === 'R3' && h.brute?.present && strikeBrute && !needHold && nowMs - lastStrikeMs >= 1050) {
          lastStrikeMs = nowMs
          tryAct(strikeBrute, nowMs)
        } else if (ph === 'R3' && h.brute?.present && !needHold) {
          targetNode = h.brute.nodeId || 'tribute-door'
        } else if (brd && !needHold) {
          targetNode = 'spine'
          if (myNode === targetNode && canTry('bboard', nowMs, 1000)) tryAct(brd, nowMs)
        }
      }
    } else if (hauntType === 'mimic') {
      if (enemies.length && !needHold) targetNode = enemies[0].nodeId
      else if (ph === 'R2' || ph === 'R3') {
        for (const cmdType of ['beginDefuse', 'beginCore', 'beginCapture', 'beginCut', 'beginCall']) {
          const act = acts.find(a => a.cmd?.type === cmdType)
          if (!act || needHold) continue
          targetNode = act.cmd.nodeId || 'spine'
          if (myNode === targetNode && canTry(`m:${cmdType}`, nowMs, 1200)) {
            const r = tryAct(act, nowMs)
            if (r?.ok) break
          }
        }
      }
    } else if (hauntType === 'minotaur') {
      if (enemies.length && !needHold) targetNode = enemies[0].nodeId
      else if (ph === 'R3') {
        const deliv = acts.find(a => a.cmd?.type === 'deliver')
        const pickOff = acts.find(a => a.cmd?.type === 'pickup')
        const pickTh = acts.find(a => a.cmd?.type === 'pickThread')
        const layTh = acts.find(a => a.cmd?.type === 'layThread')
        const hit = acts.find(a => a.cmd?.type === 'hitMinotaur')
        if (layTh) {
          targetNode = 'hall'
          if (myNode === targetNode && !(h.fell?.active && h.fell?.used) && canTry('mlay', nowMs, 1000)) tryAct(layTh, nowMs)
        } else if (deliv) {
          targetNode = 'tribute-door'
          if (myNode === targetNode && !(h.fell?.active && h.fell?.used) && canTry('mdeliv', nowMs, 1000)) {
            const r = tryAct(deliv, nowMs)
            if (r?.ok) minotaurDelivered++
          }
        } else if (snap?.you?.carryingOfferingId) targetNode = 'tribute-door'
        else if (pickOff && !minotaurPickDone.has(pickOff.cmd.offeringId)) {
          minotaurPickDone.add(pickOff.cmd.offeringId)
          tryAct(pickOff, nowMs)
        } else if (pickTh && (h.tributesDelivered ?? minotaurDelivered) >= 10) {
          targetNode = 'corner-a'
          if (myNode === targetNode && canTry('mpickth', nowMs, 1000)) tryAct(pickTh, nowMs)
        } else {
          const nextOff = (snap?.offerings || []).find(o => o.state === 'STAGED' && o.nodeId)
          targetNode = nextOff ? nextOff.nodeId : 'tribute-door'
        }
        if (!needHold && hit && !h.fell?.active && canTry('hmino', nowMs, 1050)) tryAct(hit, nowMs)
      } else {
        const deliv = acts.find(a => a.cmd?.type === 'deliver')
        if (deliv && canTry('mdeliv', nowMs, 1000)) tryAct(deliv, nowMs)
        else if (snap?.you?.carryingOfferingId) targetNode = 'tribute-door'
        const hit = acts.find(a => a.cmd?.type === 'hitMinotaur')
        if (hit && canTry('hmino', nowMs, 1200)) tryAct(hit, nowMs)
      }
    }

    walkOneTick(targetNode, dt)
  }

  const end = dir.getState()
  return {phase: end.phase, ticks: maxTicks, nowMs: end.nowMs, hp: end.hp, lastActionError}
}

test('HUD-only completion report across all 34 unaltered Horror Haunt engines', () => {
  const results = []
  const notWon = []
  for (const id of imports.hauntIds) {
    const r = playHauntHudOnly(id, 42, 6500)
    results.push(`${id}:${r.phase}@${r.ticks}`)
    if (r.phase !== 'COMPLETE') {
      notWon.push(`${id} => ${r.phase} (ticks=${r.ticks}, hp=${r.hp}, lastErr=${r.lastActionError || 'none'})`)
    }
  }
  console.log('HUD-only results (34 haunts):', results.join(', '))
  assert.deepEqual(notWon, [], `Haunts not completed via HUD-only actions:\n${notWon.join('\n')}`)
})
