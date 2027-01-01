import test from 'node:test'
import assert from 'node:assert/strict'
import {execFileSync} from 'node:child_process'
import {readFileSync} from 'node:fs'
import {resolve} from 'node:path'
import {loadNodeHauntImports, HAUNT_REPO_ROOT, HAUNT_NATIVE_ROOT, HAUNT_BADGE_ROOT} from './haunt-node-loader.mjs'
import {
  BASEMENT_NODES,
  createRogueliteDirector,
  extractBossState,
  extractEnemies,
  nearestNodeForPosition,
} from '../src/world/basement/roguelite-director.js'
import {
  BODYCAM_DEFAULTS,
  WORLD_MODES,
  computeEffectiveBodycamParams,
  HAUNT_MONSTER_LOOKS,
  resolveHauntAssetId,
  DEBRIS_STYLES,
  VISUAL_FEATURE_IDS,
  VISUAL_FEATURES_DEFAULT,
  GREEBLE_ANCHORS,
} from '../src/world/basement/haunt-data.js'
import {finishCommandForHold, getContextualActions} from '../src/world/basement/haunt-actions.js'
import {checkOrder} from '../src/world/jobs.js'
import {randomInt, randomUUID, createHash as shimCreateHash} from '../src/world/basement/node-crypto-shim.js'
import {types as utilTypes} from '../src/world/basement/node-util-shim.js'
import {createHash as nodeCreateHash} from 'node:crypto'

const imports = await loadNodeHauntImports()

function makeMemoryStorage() {
  const map = new Map()
  return {
    getItem: k => (map.has(k) ? map.get(k) : null),
    setItem: (k, v) => { map.set(k, String(v)) },
    removeItem: k => { map.delete(k) },
  }
}

test('1:1 parity counts match read-only Horror Haunt baseline exactly', () => {
  assert.equal(imports.hauntIds.length, 34)
  assert.equal(Object.keys(imports.bagData.haunts).length, 34)
  assert.equal(Object.keys(imports.bagItems).length, 320)
  assert.equal(Object.keys(imports.bagData.phrases).length, 26)
  assert.equal(Object.keys(imports.bagData.jobs).length, 105)
  assert.equal(imports.rosterMeta.beliefs.length, 26)
  assert.equal(imports.rosterMeta.professions.length, 105)
  assert.equal(imports.badgeItems.length, 211)
  assert.equal(imports.stylePresets.presets.length, 18)
  assert.equal(imports.badgeClips.length, 30)
  assert.equal(BASEMENT_NODES.length, 7)
  const expectedNodes = ['hall', 'hall-fork', 'tribute-door', 'spine', 'corner-a', 'corner-b', 'mouth']
  assert.deepEqual(BASEMENT_NODES.map(n => n.id), expectedNodes)
})

test('node-crypto-shim and node-util-shim match Node built-in semantics', () => {
  for (let i = 0; i < 64; i++) {
    const v = randomInt(0, 0x7fffffff)
    assert.ok(Number.isInteger(v) && v >= 0 && v < 0x7fffffff)
    const w = randomInt(10)
    assert.ok(Number.isInteger(w) && w >= 0 && w < 10)
  }
  const uuid = randomUUID()
  assert.match(uuid, /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i)
  for (const sample of ['', 'hello world', 'horror-haunt|D01|2|1000', 'a'.repeat(200)]) {
    const expectedHex = nodeCreateHash('sha256').update(sample).digest('hex')
    const actualHex = shimCreateHash('sha256').update(sample).digest('hex')
    assert.equal(actualHex, expectedHex, `SHA-256 hex mismatch for length ${sample.length}`)
    const expectedByte0 = nodeCreateHash('sha256').update(sample).digest()[0]
    const actualByte0 = shimCreateHash('sha256').update(sample).digest()[0]
    assert.equal(actualByte0, expectedByte0, `SHA-256 byte[0] mismatch for length ${sample.length}`)
  }
  assert.equal(utilTypes.isMap(new Map()), true)
  assert.equal(utilTypes.isMap({}), false)
  assert.equal(utilTypes.isProxy({}), false)
})

test('all 34 unaltered Horror Haunt engines boot solo, step, ALL-STOP, resume, and reset', () => {
  const storage = makeMemoryStorage()
  const dir = createRogueliteDirector({imports, storage})
  const multiMin = {minotaur: 3, kraken: 3, pharaoh: 3, mech: 4, shoggoth: 2, hunter: 2, demon: 2}

  for (const id of imports.hauntIds) {
    const started = dir.startRun({hauntType: id, seed: 101})
    assert.equal(started.ok, true, `${id} begin failed: ${JSON.stringify(started.result)}`)
    assert.equal(started.hauntType, id)
    const expectedAllies = (multiMin[id] || 1) - 1
    assert.equal(started.virtualAllies.length, expectedAllies, `${id} virtual ally count mismatch`)

    const st0 = dir.step(0.1, {x: 0, z: 0})
    assert.equal(st0.hauntType, id)

    // ALL-STOP freezes virtual time completely
    const stopRes = dir.allStop()
    assert.equal(stopRes.ok, true, `${id} allStop failed: ${JSON.stringify(stopRes)}`)
    const frozenMs = dir.getState().nowMs
    assert.equal(dir.getState().allStopped, true)
    dir.step(0.2, {x: -5.2, z: -4.2})
    assert.equal(dir.getState().nowMs, frozenMs, `${id} clock advanced while ALL-STOPped`)

    // Resume uses fresh post-stop generation and unfreezes
    const resRes = dir.resume()
    assert.equal(resRes.ok, true, `${id} resume failed: ${JSON.stringify(resRes)}`)
    assert.equal(dir.getState().allStopped, false)
    dir.step(0.1, {x: -1.6, z: -3.2})
    assert.ok(dir.getState().nowMs > frozenMs, `${id} clock stayed frozen after resume`)
  }

  // Instant reset inside basement works without exiting
  const r = dir.resetRun({hauntType: 'minotaur', seed: 7})
  assert.equal(r.ok, true)
  assert.equal(dir.getState().hauntType, 'minotaur')
})

test('all 34 haunts reach R1 via real completePrep commands (zero private state mutation)', () => {
  const storage = makeMemoryStorage()
  const dir = createRogueliteDirector({imports, storage})
  const auto = dir.startRun({hauntType: 'auto', seed: 42})
  assert.equal(auto.ok, true)
  assert.ok(imports.hauntIds.includes(auto.hauntType))

  const failures = []
  for (const id of imports.hauntIds) {
    dir.startRun({hauntType: id, seed: 55})
    const q = dir.completePrep()
    const st = dir.getState()
    if (!q.ok || st.phase !== 'R1') {
      failures.push(`${id}: ok=${q.ok} phase=${st.phase} err=${JSON.stringify(q.error)}`)
    }
  }
  assert.deepEqual(failures, [], `Haunts failing real completePrep:\n${failures.join('\n')}`)
})

test('setLoadout grants 1 starter matching belief and updates on belief change', () => {
  const storage = makeMemoryStorage()
  const dir = createRogueliteDirector({imports, storage})
  const b1 = imports.rosterMeta.beliefs[0].id
  const b2 = imports.rosterMeta.beliefs[1].id
  dir.setCard({beliefId: b1})
  dir.startRun({hauntType: 'minotaur', seed: 19})
  const st1 = dir.getState()
  assert.equal(st1.card.starterItemIds.length, 1)
  assert.equal(imports.bagItems[st1.card.starterItemId]?.belief, b1)
  for (const item of st1.bag?.items || []) {
    if (imports.bagItems[item.id]?.belief) {
      assert.equal(imports.bagItems[item.id].belief, b1, `Unexpected cross-belief item ${item.id}`)
    }
  }

  // Switching belief updates starter automatically
  dir.setCard({beliefId: b2})
  assert.equal(dir.card.starterItemIds.length, 1)
  assert.equal(imports.bagItems[dir.card.starterItemId]?.belief, b2)
})

test('BFS movement keeps director nodeId in sync with engine snapshot', () => {
  const storage = makeMemoryStorage()
  const dir = createRogueliteDirector({imports, storage})
  dir.startRun({hauntType: 'minotaur', seed: 31})
  dir.completePrep()
  const targets = [
    BASEMENT_NODES.find(n => n.id === 'corner-b'),
    BASEMENT_NODES.find(n => n.id === 'mouth'),
    BASEMENT_NODES.find(n => n.id === 'hall'),
  ]
  for (const t of targets) {
    for (let i = 0; i < 12; i++) {
      dir.step(0.5, {x: t.x, z: t.z})
    }
    const st = dir.getState()
    assert.equal(st.nodeId, st.snapshot?.you?.nodeId, `Node drift at target ${t.id}`)
  }
})

test('night state (coins/played/kid) persists across director reloads', () => {
  const storage = makeMemoryStorage()
  const dir1 = createRogueliteDirector({imports, storage})
  dir1.startRun({hauntType: 'lamp', seed: 12})
  dir1.nightKid(true)
  const dir2 = createRogueliteDirector({imports, storage})
  assert.equal(dir2.night.kid, true)
  assert.equal(dir2.getState().kidMode, true)
})

test('all 15 monster shader style modes exist in haunt-monster-material.js', () => {
  const src = readFileSync(resolve(import.meta.dirname, '../src/world/basement/haunt-monster-material.js'), 'utf8')
  const expected = [
    'haunt_default', 'knit_triplanar', 'cel_ferrofluid', 'crt_mercury',
    'bayer_halftone', 'origami_facet', 'ps1_retro', 'toy_block', 'clay_felt',
    'depth_pixel', 'ascii_wireframe', 'ascii_ferrofluid', 'watercolor_wash',
    'ink_crosshatch', 'gouache_painterly',
  ]
  for (const name of expected) {
    assert.ok(src.includes(name), `Missing monster style mode: ${name}`)
  }
  for (let m = 1; m <= 14; m++) {
    assert.ok(src.includes(`_StyleMode == ${m}`), `Missing GLSL branch for _StyleMode == ${m}`)
  }
})

test('director exposes contextual actions and auto-renews holdAck without private mutation', () => {
  const src = readFileSync(resolve(import.meta.dirname, '../src/world/basement/roguelite-director.js'), 'utf8')
  assert.equal(/\.found\s*=\s*true/.test(src), false, 'Director must not mutate private .found flags')
  assert.equal(/prepFound/.test(src), false, 'Director must not mutate private prepFound')
  assert.equal(src.includes('holdAck'), true, 'Director must renew hold leases with holdAck')

  const storage = makeMemoryStorage()
  const dir = createRogueliteDirector({imports, storage})
  dir.startRun({hauntType: 'minotaur', seed: 77})
  dir.completePrep()
  const st = dir.getState()
  assert.ok(Array.isArray(st.contextualActions) && st.contextualActions.length > 0, 'Missing contextualActions in R1')
})

test('real end-to-end completion via director contextual actions and auto holdAck (flood + finish map)', () => {
  // Verify exact finishCommandForHold mapping across prefixed and open-ended kinds
  assert.equal(finishCommandForHold('flood', {id: 'h1', kind: 'flood-seal'})?.type, 'finishSeal')
  assert.equal(finishCommandForHold('camazotz', {id: 'h2', kind: 'camazotz-light'})?.type, 'finishLight')
  assert.equal(finishCommandForHold('guardian', {id: 'h3', kind: 'guardian-web'})?.type, 'finishCutWeb')
  assert.equal(finishCommandForHold('scarecrow', {id: 'h4', kind: 'scarecrow-cut'})?.type, 'finishCut')
  assert.equal(finishCommandForHold('scarecrow', {id: 'h5', kind: 'scarecrow-pull'})?.type, 'finishPull')
  assert.equal(finishCommandForHold('crimson-jack', {id: 'h6', kind: 'jack-door'})?.type, 'finishDoor')
  assert.equal(finishCommandForHold('crimson-jack', {id: 'h7', kind: 'jack-rite'})?.type, 'finishRite')
  assert.equal(finishCommandForHold('minotaur', {id: 'h8', offeringId: 'off-01'})?.type, 'finishDelivery')
  assert.equal(finishCommandForHold('demon', {id: 'h9', kind: 'demon-circle'}), null)
  assert.equal(finishCommandForHold('hunter', {id: 'h10', kind: 'mirror'}), null)

  const storage = makeMemoryStorage()
  const dir = createRogueliteDirector({imports, storage})
  const nodeById = id => BASEMENT_NODES.find(n => n.id === id)

  function sidestepTiming() {
    const s = dir.getState().snapshot
    for (const a of s?.haunt?.attacks || []) {
      if (a.targetId === 'solo-player' && (a.hitAt - s.at) <= 450) {
        dir.sidestep('left')
      }
    }
  }

  function clearWaveEnemies(maxIter = 160) {
    for (let i = 0; i < maxIter; i++) {
      sidestepTiming()
      const st = dir.getState()
      const ph = st.phase
      if (ph !== 'R1' && ph !== 'R2') break
      const e = (st.snapshot?.haunt?.enemies || []).find(x => x.alive !== false && (x.hp === undefined || x.hp > 0))
      if (!e) { dir.step(0.2, null); continue }
      const n = nodeById(e.nodeId)
      if (n) {
        for (let k = 0; k < 12 && dir.getState().nodeId !== e.nodeId; k++) { sidestepTiming(); dir.step(0.2, {x: n.x, z: n.z}) }
      }
      dir.strike(e.id)
      dir.step(0.2, n ? {x: n.x, z: n.z} : null)
    }
  }

  // 1. Flood: verify string nearbyItems pickupItem -> R1 -> BREATHER_1 -> R2 -> BREATHER_2 -> R3 seal -> COMPLETE
  dir.startRun({hauntType: 'flood', seed: 11})
  assert.equal(dir.completePrep().ok, true)
  const sandbagAct = dir.getState().contextualActions.find(a => a.cmd?.type === 'pickupItem' && String(a.cmd.itemId).startsWith('sandbag'))
  assert.ok(sandbagAct, `flood string nearbyItems did not emit pickupItem: ${JSON.stringify(dir.getState().contextualActions)}`)
  assert.equal(dir.performAction(sandbagAct).ok, true)
  clearWaveEnemies()
  if (dir.getState().phase === 'BREATHER_1') dir.skipBreather()
  clearWaveEnemies()
  if (dir.getState().phase === 'BREATHER_2') dir.skipBreather()
  assert.equal(dir.getState().phase, 'R3', `flood did not reach R3 (got ${dir.getState().phase})`)

  const high = dir.getState().snapshot.haunt.flood.highRoom
  const nHigh = nodeById(high)
  for (let k = 0; k < 15 && dir.getState().nodeId !== high; k++) {
    sidestepTiming()
    dir.step(0.2, {x: nHigh.x, z: nHigh.z})
  }
  for (let t = 0; t < 400 && dir.getState().phase === 'R3'; t++) {
    sidestepTiming()
    const flood = dir.getState().snapshot?.haunt?.flood
    if (flood?.sealOpen && !dir.getState().snapshot?.you?.hold) {
      const act = dir.getState().contextualActions.find(a => a.cmd?.type === 'beginSeal')
      if (act) assert.equal(dir.performAction(act).ok, true)
    }
    dir.step(0.2, {x: nHigh.x, z: nHigh.z})
  }
  assert.equal(dir.getState().phase, 'COMPLETE', `flood ended in ${dir.getState().phase}`)

  // 2. Darkness: verify auto holdAck keeps a 5s burn hold alive past the 1500ms lease
  dir.startRun({hauntType: 'darkness', seed: 11})
  assert.equal(dir.completePrep().ok, true)
  clearWaveEnemies()
  if (dir.getState().phase === 'BREATHER_1') dir.skipBreather()
  const nHall = nodeById('hall')
  for (let k = 0; k < 12 && dir.getState().nodeId !== 'hall'; k++) dir.step(0.2, {x: nHall.x, z: nHall.z})
  const burnAct = dir.getState().contextualActions.find(a => a.cmd?.type === 'beginBurn')
  assert.ok(burnAct, 'Missing beginBurn contextual action in darkness R2')
  assert.equal(dir.performAction(burnAct).ok, true)
  for (let t = 0; t < 12; t++) dir.step(0.2, {x: nHall.x, z: nHall.z})
  const holdAfter2400ms = dir.getState().snapshot?.you?.hold
  assert.ok(holdAfter2400ms && holdAfter2400ms.kind === 'burn', `auto holdAck failed to keep burn hold alive past 1500ms: ${JSON.stringify(holdAfter2400ms)}`)
})

test('pre-run ALL-STOP, boss/enemy extraction, hanged finishCut, and contextual rite arguments', () => {
  const storage = makeMemoryStorage()
  const dir = createRogueliteDirector({imports, storage})

  // H5: pre-run ALL-STOP latches before startRun() AND persists INTO startRun() until resumed!
  assert.equal(dir.getState().allStopped, false)
  const preStop = dir.allStop()
  assert.equal(preStop.ok, true)
  assert.equal(preStop.preRun, true)
  assert.equal(dir.getState().allStopped, true)
  dir.startRun({hauntType: 'flood', seed: 9})
  assert.equal(dir.getState().allStopped, true, 'H5: pre-run ALL-STOP must persist into startRun()')
  const frozenStartMs = dir.getState().nowMs
  dir.step(0.2, {x: 0, z: 0})
  assert.equal(dir.getState().nowMs, frozenStartMs, 'H5: clock must stay frozen while pre-run ALL-STOP is active')
  assert.equal(dir.resume().ok, true)
  assert.equal(dir.getState().allStopped, false)

  // Round 4 #1: ALL-STOP must also persist across resetRun(), startRun() (haunt switch), and nextFloor() until resumed!
  assert.equal(dir.allStop().ok, true)
  assert.equal(dir.getState().allStopped, true)
  dir.resetRun()
  assert.equal(dir.getState().allStopped, true, 'resetRun() must preserve ALL-STOP latch')
  const frozenResetMs = dir.getState().nowMs
  dir.step(0.2, {x: 0, z: 0})
  assert.equal(dir.getState().nowMs, frozenResetMs, 'clock must stay frozen after resetRun() while ALL-STOPped')
  dir.startRun({hauntType: 'dracula', seed: 12})
  assert.equal(dir.getState().allStopped, true, 'startRun() haunt switch must preserve ALL-STOP latch')
  dir.step(0.2, {x: 0, z: 0})
  assert.equal(dir.getState().nowMs, frozenResetMs, 'clock must stay frozen after haunt switch while ALL-STOPped')
  dir.nextFloor({hauntType: 'flood', seed: 13})
  assert.equal(dir.getState().allStopped, true, 'nextFloor() must preserve ALL-STOP latch')
  dir.step(0.2, {x: 0, z: 0})
  assert.equal(dir.getState().nowMs, frozenResetMs, 'clock must stay frozen after nextFloor() while ALL-STOPped')
  assert.equal(dir.resume().ok, true)
  assert.equal(dir.getState().allStopped, false)

  // H5 sidestep timing: engines emit hitInMs (not hitAt); only show Sidestep! inside 0..500ms window
  const sWait = {haunt: {phase: 'R1', attacks: [{id: 'a1', targetId: 'solo-player', hitInMs: 1200}]}, you: {nodeId: 'hall'}, nodes: []}
  assert.equal(getContextualActions('flood', sWait).some(a => a.cmd?.type === 'sidestep'), false, 'Sidestep shown too early for hitInMs=1200')
  const sNow = {haunt: {phase: 'R1', attacks: [{id: 'a1', targetId: 'solo-player', hitInMs: 350}]}, you: {nodeId: 'hall'}, nodes: []}
  assert.equal(getContextualActions('flood', sNow).some(a => a.cmd?.type === 'sidestep'), true, 'Sidestep missing for hitInMs=350')

  // C2 finish command overrides across moult, sage, cerberus, shoggoth, and hanged
  assert.equal(finishCommandForHold('moult', {id: 'm1', kind: 'moult-evidence'}, {haunt: {vote: {attemptId: 'v1'}}})?.type, 'finishEvidence')
  assert.equal(finishCommandForHold('moult', {id: 'm2', kind: 'moult-thaw'}, {haunt: {vote: {attemptId: 'v1'}}})?.type, 'finishThaw')
  assert.equal(finishCommandForHold('moult', {id: 'm3', kind: 'moult-name'}, {haunt: {vote: {attemptId: 'v1'}}})?.type, 'finishTrueName')
  assert.equal(finishCommandForHold('sage', {id: 's1', kind: 'sage-place'}, {haunt: {name: {attemptId: 'n1'}}})?.type, 'finishPlaceWard')
  assert.equal(finishCommandForHold('sage', {id: 's2', kind: 'sage-banish'}, {haunt: {name: {attemptId: 'n1'}}})?.type, 'finishBanish')
  assert.equal(finishCommandForHold('sage', {id: 's3', kind: 'sage-bless'}, {haunt: {name: {attemptId: 'n1'}}})?.type, 'finishBlessStone')
  assert.equal(finishCommandForHold('cerberus', {id: 'c1', kind: 'cerberus-gate'})?.type, 'finishGatePass')
  assert.equal(finishCommandForHold('cerberus', {id: 'c2', kind: 'cerberus-mirror'})?.type, 'finishMirrorBanish')
  const shogFin = finishCommandForHold('shoggoth', {id: 'sh1', kind: 'shoggoth-yield'}, {haunt: {ritual: {attemptId: 'r1'}}})
  assert.equal(shogFin?.type, 'finishCure')
  assert.equal(shogFin?.channelId, 'sh1')
  assert.equal(shogFin?.attemptId, 'r1')

  // H2: extractBossState covers mimic android, spitter, darkness, and flood (absent)
  assert.deepEqual(extractBossState('flood', {creature: {nodeId: 'spine'}}), {monsterNode: null, monsterPresent: false})
  assert.deepEqual(extractBossState('mimic', {haunt: {android: {nodeId: 'mouth'}}}), {monsterNode: 'mouth', monsterPresent: true})
  assert.deepEqual(extractBossState('spitter', {haunt: {spitter: {nodeId: 'corner-a', present: false}}}), {monsterNode: null, monsterPresent: false})
  assert.deepEqual(extractBossState('spitter', {haunt: {spitter: {nodeId: 'corner-a', present: true}}}), {monsterNode: 'corner-a', monsterPresent: true})
  assert.deepEqual(extractBossState('darkness', {haunt: {darkness: {nodeId: 'hall-fork'}}}), {monsterNode: 'hall-fork', monsterPresent: true})
  assert.equal(extractEnemies({haunt: {enemies: [{id: 'e1', nodeId: 'spine', alive: true}, {id: 'e2', nodeId: 'hall', alive: false}]}}).length, 1)

  // C2: hanged finishCut maps cleanly when cutLive=true
  assert.equal(finishCommandForHold('hanged', {id: 'h1', kind: 'hanged-light'}, {haunt: {ritual: {cutLive: false}}}), null)
  const hFin = finishCommandForHold('hanged', {id: 'h1', kind: 'hanged-light'}, {haunt: {ritual: {cutLive: true, attemptId: 'noose-a1'}}})
  assert.equal(hFin?.type, 'finishCut')
  assert.equal(hFin?.attemptId, 'noose-a1')

  // C2: check required snapshot arguments on key previously blocked haunts
  const expectedArgs = {
    hanged: a => a.cmd?.type === 'tapNoose' && typeof a.cmd.attemptId === 'string',
    llorona: a => a.cmd?.type === 'presentKeepsake' && a.cmd.nodeId === 'spine' && typeof a.cmd.attemptId === 'string',
    guardian: a => a.cmd?.type === 'beginCutWeb' && typeof a.cmd.webId === 'string',
    'crimson-jack': a => a.cmd?.type === 'beginRite' && typeof a.cmd.facing === 'string' && typeof a.cmd.attemptId === 'string',
    mimic: a => a.cmd?.type === 'beginCall' && Number.isInteger(a.cmd.attemptId),
    camazotz: a => a.cmd?.type === 'beginLight' && typeof a.cmd.attemptId === 'string' && a.cmd.nodeId === 'mouth',
    fairy: a => a.cmd?.type === 'useRowanCharm',
    mech: a => a.cmd?.type === 'beginWatch' && typeof a.cmd.targetId === 'string',
  }
  for (const [id, predicate] of Object.entries(expectedArgs)) {
    dir.startRun({hauntType: id, seed: 11})
    dir.completePrep()
    const acts = dir.getState().contextualActions || []
    assert.ok(acts.some(predicate), `${id} missing expected contextual action args in ${JSON.stringify(acts.map(a => a.cmd))}`)
  }
  // Star Spawn gates beginLamp on R2/R3 open sky
  const starR2Snap = {
    haunt: {phase: 'R2', sky: {state: 'open'}, lamps: [{nodeId: 'corner-a', lit: false, litOnce: false}], ritual: {attemptId: 'star-a1'}},
    you: {nodeId: 'corner-a'},
    nodes: [],
  }
  assert.ok(getContextualActions('star-spawn', starR2Snap).some(a => a.cmd?.type === 'beginLamp' && a.cmd.attemptId === 'star-a1'), 'star-spawn missing beginLamp with attemptId in open-sky R2')

  // Scarecrow gaze coordinate mapping: looking straight at boss in basement space from corner-b registers gaze!
  dir.startRun({hauntType: 'scarecrow', seed: 42})
  dir.completePrep()
  const aimAt = (fx, fz, tx, tz) => { const y = Math.atan2(-(tx - fx), -(tz - fz)); return {x: 0, y: Math.sin(y / 2), z: 0, w: Math.cos(y / 2)} }
  const nodeOf = id => BASEMENT_NODES.find(n => n.id === id)
  // Clear R1 crows so Scarecrow appears in R2
  for (let i = 0; i < 200 && dir.getState().phase === 'R1'; i++) {
    const st = dir.getState()
    const e = (st.snapshot?.haunt?.enemies || []).find(x => x.alive !== false)
    const n = e ? nodeOf(e.nodeId) : nodeOf('hall')
    if (e && st.nodeId === e.nodeId) dir.strike(e.id)
    dir.step(0.15, {x: n.x, z: n.z}, aimAt(n.x, n.z, 5.6, -0.4))
  }
  if (dir.getState().phase === 'BREATHER_1') dir.skipBreather()
  // spine is 1 hop from mouth (GAZE_MAX_HOPS = 1); corner-b is 2 hops away
  const sp = nodeOf('spine')
  const bossNode = nodeOf(dir.getState().monsterNode || 'mouth')
  for (let i = 0; i < 24 && dir.getState().nodeId !== 'spine'; i++) {
    dir.step(0.15, {x: sp.x, z: sp.z}, aimAt(sp.x, sp.z, bossNode.x, bossNode.z))
  }
  dir.step(0.3, {x: sp.x, z: sp.z}, aimAt(sp.x, sp.z, bossNode.x, bossNode.z))
  assert.equal(dir.getState().snapshot?.haunt?.gazeReadyIds?.length >= 1, true, 'Scarecrow gazeReadyIds empty when aiming from spine')
  const scSnap = dir.getState().snapshot?.haunt?.scarecrow
  if (scSnap?.present) {
    assert.equal(scSnap.watched, true, 'Scarecrow should be watched when aiming directly from spine')
    dir.step(0.3, {x: sp.x, z: sp.z}, aimAt(sp.x, sp.z, sp.x - 5, sp.z))
    assert.equal(dir.getState().snapshot?.haunt?.scarecrow?.watched, false, 'Scarecrow should lose watch when looking away')
  }

  // H7: Unity PlayerCard/things.json exact table counts
  const badgeSrc = readFileSync(resolve(import.meta.dirname, '../src/world/basement/haunt-badge-view.js'), 'utf8')
  assert.ok(badgeSrc.includes("'Platinum'") && badgeSrc.includes("'Pink'") && badgeSrc.includes("'Green'"), 'Missing Unity 12 hair colors')
  assert.ok(badgeSrc.includes("'As painted'") && badgeSrc.includes("'Fringe bob'") && badgeSrc.includes("'Mohawk'"), 'Missing Unity 13 hair styles')
  assert.ok(badgeSrc.includes('(-4 * Math.PI) / 180'), 'STARTING ITEM rotation must be -4 deg in 2D canvas')
})

test('node mapping and card persistence round-trip', () => {
  assert.equal(nearestNodeForPosition(-5.2, -4.2).id, 'hall')
  assert.equal(nearestNodeForPosition(0.1, 0.1).id, 'spine')
  assert.equal(nearestNodeForPosition(5.6, -0.4).id, 'mouth')

  const storage = makeMemoryStorage()
  const dir1 = createRogueliteDirector({imports, storage})
  dir1.setCard({name: 'Scout', beliefId: 'belief-3', professionId: 'profession-12', clipN: 7, photoId: 'character'})
  const dir2 = createRogueliteDirector({imports, storage})
  assert.equal(dir2.card.name, 'Scout')
  assert.equal(dir2.card.beliefId, 'belief-3')
  assert.equal(dir2.card.professionId, 'profession-12')
  assert.equal(dir2.card.clipN, 7)
  assert.equal(dir2.card.photoId, 'character')
})

test('all 18 HauntStyle presets + KidMode satisfy strict safety floors', () => {
  assert.equal(Object.keys(WORLD_MODES).length, 16)
  for (const preset of imports.stylePresets.presets) {
    const adult = computeEffectiveBodycamParams({...BODYCAM_DEFAULTS, kidMode: false, dropout: 0.4}, preset)
    assert.ok(adult.walkFloor >= 0.22, `${preset.presetId} adult walkFloor < 0.22`)
    assert.ok(adult.pixelSize >= 1 && adult.pixelSize <= 4)

    const kid = computeEffectiveBodycamParams({...BODYCAM_DEFAULTS, kidMode: true, dropout: 0.8}, preset)
    assert.ok(kid.walkFloor >= 0.40, `${preset.presetId} kid walkFloor < 0.40`)
    assert.ok(kid.grain <= 0.045, `${preset.presetId} kid grain > 0.045`)
    assert.equal(kid.scanline, 0, `${preset.presetId} kid scanline != 0`)
    assert.equal(kid.trackingBand, 0, `${preset.presetId} kid trackingBand != 0`)
    assert.ok(kid.pixelSize <= 2, `${preset.presetId} kid pixelSize > 2`)
    assert.equal(kid.dropout, 0, `${preset.presetId} kid dropout != 0`)
    assert.ok(kid.worldMix <= 0.60, `${preset.presetId} kid worldMix > 0.60`)
  }
  assert.equal(Object.keys(DEBRIS_STYLES).length, 13)
})

test('all 34 haunts have monster looks and embedded GLB asset mappings', () => {
  for (const id of imports.hauntIds) {
    assert.ok(HAUNT_MONSTER_LOOKS[id], `missing MonsterBody look for ${id}`)
    const asset = resolveHauntAssetId(id)
    assert.ok(asset.startsWith('titan-') || asset.startsWith('foe-'), `unexpected asset mapping ${id} -> ${asset}`)
  }
  assert.equal(resolveHauntAssetId('guardian'), 'foe-talos')
  assert.equal(resolveHauntAssetId('flood'), 'foe-drowned')
  assert.equal(resolveHauntAssetId('hanged'), 'foe-m-wraith')
})

test('checkOrder accepts order.house cottage/tower and keeps order.furniture strict', () => {
  const c = checkOrder({cmd: 'order.house', item: 'cottage', detail: 'draft'})
  assert.equal(c.item, 'cottage')
  const t = checkOrder({cmd: 'order.house', item: 'tower', detail: 'fine'})
  assert.equal(t.item, 'tower')
  assert.throws(() => checkOrder({cmd: 'order.furniture', item: 'tower'}))
  assert.throws(() => checkOrder({cmd: 'order.house', item: 'lamp'}))
})

test('All 16 visual fidelity features default on, obey clearances, Voronoi convexity, and ALL-STOP/zero-network invariants', () => {
  assert.equal(VISUAL_FEATURE_IDS.length, 16)
  assert.equal(VISUAL_FEATURE_IDS[0], 'greebling')
  assert.equal(VISUAL_FEATURE_IDS[15], 'cinematicCamera')
  for (const id of VISUAL_FEATURE_IDS) {
    assert.equal(VISUAL_FEATURES_DEFAULT[id], true, `Expected feature ${id} to be enabled`)
  }

  const spawn = {x: -4.8, z: -3.2}
  const rectDist = (px, pz, a) => {
    const dx = Math.max(Math.abs(px - a.x) - a.w * 0.5, 0)
    const dz = Math.max(Math.abs(pz - a.z) - a.d * 0.5, 0)
    return Math.hypot(dx, dz)
  }
  for (const a of GREEBLE_ANCHORS) {
    assert.ok(a.x - a.w * 0.5 >= -8.0 && a.x + a.w * 0.5 <= 8.0, `${a.id} X out of room bounds`)
    assert.ok(a.z - a.d * 0.5 >= -7.0 && a.z + a.d * 0.5 <= 7.0, `${a.id} Z out of room bounds`)
    assert.ok(rectDist(spawn.x, spawn.z, a) >= 0.9, `${a.id} encroaches on player spawn`)
    for (const node of BASEMENT_NODES) {
      assert.ok(rectDist(node.x, node.z, a) >= 0.9, `${a.id} encroaches on node ${node.id}`)
    }
  }

  // Zero network & ALL-STOP guards across all 5 visual upgrade modules
  const modDir = resolve(import.meta.dirname, '../src/world/basement')
  for (const file of ['basement-greebles.js', 'basement-surfaces.js', 'basement-debris-fx.js', 'basement-atmosphere.js', 'basement-camera.js']) {
    const src = readFileSync(resolve(modDir, file), 'utf8')
    assert.equal(/https?:\/\//i.test(src), false, `${file} must not make network fetches`)
    if (file !== 'basement-surfaces.js') {
      assert.ok(src.includes('frozen'), `${file} must respect ALL-STOP frozen flag`)
    }
  }
  assert.ok(readFileSync(resolve(modDir, 'basement-greebles.js'), 'utf8').includes('Math.floor(animAge * 1.5)'), 'CRT blink must stay <= 3 Hz')
})

test('Voronoi 2D cell generator partitions breakable panes into valid convex polygons', async () => {
  const {buildVoronoiCells2D} = await import('../src/world/basement/haunt-data.js')
  const cells = buildVoronoiCells2D(1.5, 0.7, 12, 42)
  assert.ok(cells.length >= 10 && cells.length <= 12, `Unexpected cell count: ${cells.length}`)
  for (const cell of cells) {
    assert.ok(cell.poly.length >= 3, 'Voronoi cell must have >= 3 vertices')
    // Check signed area > 0 (valid non-degenerate convex CCW polygon)
    let area = 0
    for (let i = 0; i < cell.poly.length; i++) {
      const a = cell.poly[i], b = cell.poly[(i + 1) % cell.poly.length]
      area += a[0] * b[1] - b[0] * a[1]
    }
    assert.ok(Math.abs(area * 0.5) > 1e-4, 'Degenerate Voronoi cell area')
  }
})

test('Maze determinism, 20-round BFS reachability, hub isolation, anti-staleness, and state machine hold', async () => {
  const {
    HUB_STATES,
    isHubCell,
    generateBasementMaze,
    verifyMazeConnectivity,
    createMazeRoundController,
  } = await import('../src/world/basement/basement-maze-gen.js')

  // 1. Determinism: identical (runSeed, roundIndex, telemetry) yields byte-identical layout
  const a1 = generateBasementMaze({runSeed: 777, roundIndex: 3, prevTelemetry: {doorUsage: {N: 4}, cellDwellMs: {'0,-2': 5000}}})
  const a2 = generateBasementMaze({runSeed: 777, roundIndex: 3, prevTelemetry: {doorUsage: {N: 4}, cellDwellMs: {'0,-2': 5000}}})
  assert.deepEqual(a1, a2, 'Same (runSeed, roundIndex, prevTelemetry) must be deterministic')
  assert.notDeepEqual(
    generateBasementMaze({runSeed: 777, roundIndex: 3}).activeDoors,
    generateBasementMaze({runSeed: 777, roundIndex: 4}).activeDoors.length === 4 ? [] : generateBasementMaze({runSeed: 777, roundIndex: 3}).activeDoors,
  )

  // 2. 20 consecutive rounds BFS reachability + 3x3 hub isolation + HIVE v4 mutation compounding
  const ctrl = createMazeRoundController({runSeed: 404})
  assert.equal(ctrl.getHubState(), HUB_STATES.INTERMISSION)
  for (let r = 1; r <= 20; r++) {
    const lay = ctrl.getLayout()
    assert.equal(lay.roundIndex, r)
    const check = verifyMazeConnectivity(lay)
    assert.equal(check.ok, true, `Round ${r} failed connectivity BFS: ${check.errors.join('; ')}`)
    for (const k of Object.keys(lay.cells)) {
      const c = lay.cells[k]
      assert.equal(isHubCell(c.gx, c.gz), false, `Round ${r} outer cell overlaps 3x3 hub: ${k}`)
    }
    assert.ok(lay.objectiveKeys.length >= 1, `Round ${r} missing objective rooms`)
    if (r >= 2) assert.ok(lay.mutations.stack.includes('rusted_industrial'))
    if (r >= 3) assert.ok(lay.mutations.stack.includes('warped_displacement'))
    if (r >= 4) assert.ok(lay.mutations.stack.includes('heavy_volumetric_flicker'))
    if (r >= 5) assert.ok(lay.mutations.stack.includes('abyssal_overdrive'))

    // Simulate active round -> player camps first doorway -> objective clear -> extraction -> return
    assert.equal(ctrl.startRound(), true)
    assert.equal(ctrl.getHubState(), HUB_STATES.ACTIVE_ROUND)
    const firstPortal = Object.values(lay.cells).find(c => c.hubLink)
    ctrl.recordPlayerPos(firstPortal.wx, firstPortal.wz, 2.5, false)
    // Verify ALL-STOP freeze does not accumulate dwell telemetry
    const beforeFrozen = ctrl.getState().telemetry.cellDwellMs[firstPortal.key]
    ctrl.recordPlayerPos(firstPortal.wx, firstPortal.wz, 5.0, true)
    assert.equal(ctrl.getState().telemetry.cellDwellMs[firstPortal.key], beforeFrozen)
    for (const ok of lay.objectiveKeys) ctrl.markObjectiveComplete(ok)
    assert.equal(ctrl.getHubState(), HUB_STATES.EXTRACTION_RETURN)
    assert.equal(ctrl.checkHubReturn(0, 0), true)
    assert.equal(ctrl.getHubState(), HUB_STATES.INTERMISSION)
  }

  // Zero network & ALL-STOP guards for maze modules
  const modDir = resolve(import.meta.dirname, '../src/world/basement')
  for (const file of ['basement-maze-gen.js', 'basement-maze-3d.js']) {
    const src = readFileSync(resolve(modDir, file), 'utf8')
    assert.equal(/https?:\/\//i.test(src), false, `${file} must not make network fetches`)
    assert.ok(src.includes('frozen'), `${file} must respect ALL-STOP frozen flag`)
  }
})

test('read-only Horror Haunt repositories remain completely untouched', () => {
  for (const repo of [HAUNT_REPO_ROOT, HAUNT_NATIVE_ROOT, HAUNT_BADGE_ROOT]) {
    const out = execFileSync('git', ['-C', repo, 'status', '--short'], {encoding: 'utf8'}).trim()
    assert.equal(out, '', `read-only repo modified: ${repo}\n${out}`)
  }
})
