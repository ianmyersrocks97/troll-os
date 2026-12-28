import test from 'node:test'
import assert from 'node:assert/strict'
import {createRoom} from '../src/world/room.js'
import {createFallback2DStage} from '../src/world/stage2d.js'
import {
  raycastColumn,
  hasLineOfSight,
  computeFogFactor,
  normalizeViewMode,
  cycleViewMode,
  stepGridMove,
  pickCenterEntity,
  collectBaseEntities,
  renderFp25D,
  renderFp2D,
  pickFp2DBlock,
} from '../src/world/fp25d-renderer.js'
import {drawMinimap} from '../src/world/fp25d-hud.js'
import {
  relativeFacingOctant,
  steppedFrame,
  getEntitySprite,
  getHandFrame,
  getSpellRingFrame,
  getAcousticCue,
} from '../src/world/fp25d-sprites.js'

function fakeThree() {
  return {
    Color: class { constructor(v) { this.value = v } },
    PerspectiveCamera: class { constructor(fov, aspect, near, far) { Object.assign(this, {fov, aspect, near, far}) } updateProjectionMatrix() {} },
  }
}

function makeSheet(cols = 100, rows = 34) {
  const buf = Array.from({length: rows}, () => Array(cols).fill(' '))
  const inks = Array.from({length: rows}, () => Array(cols).fill(''))
  return {
    cols, rows, buf, inks,
    put(c, r, ch, ink) { if (c >= 0 && r >= 0 && c < cols && r < rows) { buf[r][c] = ch; inks[r][c] = ink } },
    write(c, r, text, ink) { [...String(text)].forEach((ch, i) => this.put(c + i, r, ch, ink)) },
    stars() {},
    text() { return buf.map(row => row.join('')).join('\n') },
  }
}

test('fp25d-sprites: 8-directional octants and stepped stop-motion frames', () => {
  // Camera at (0, 5) looking at sprite at (0, 0) facing yaw=0 (+Z toward camera)
  const front = relativeFacingOctant(0, 0, 5, 0, 0)
  assert.equal(front.facing, 'front')
  const back = relativeFacingOctant(Math.PI, 0, 5, 0, 0)
  assert.equal(back.facing, 'back')
  const right = relativeFacingOctant(-Math.PI / 2, 0, 5, 0, 0)
  assert.equal(right.facing, 'side_r')
  const left = relativeFacingOctant(Math.PI / 2, 0, 5, 0, 0)
  assert.equal(left.facing, 'side_l')

  assert.equal(steppedFrame(0.0, 8, 4), 0)
  assert.equal(steppedFrame(0.13, 8, 4), 1)
  assert.equal(steppedFrame(0.5, 8, 4), 0)
  assert.equal(steppedFrame(0.37, 8, 4, true), 0, 'reduced motion holds frame 0')

  const sp = getEntitySprite({kind: 'bot', x: 0, z: 0, yaw: 0, state: 'WORK'}, {timeSec: 0.25, camX: 0, camZ: 4})
  assert.equal(sp.facing, 'front')
  assert.ok(sp.rows.length >= 3)
  assert.equal(getHandFrame('punch', 0.12).action, 'punch')
  assert.ok(getSpellRingFrame(0.1).rows.length === 3)
  assert.equal(getAcousticCue({kind: 'foe', isBoss: false}, 5), '[WARN]')
  assert.equal(getAcousticCue({kind: 'bot', state: 'WORK'}, 5), '[WORK]')
  assert.equal(getAcousticCue({kind: 'bot', state: 'WORK'}, 30), null)
})

test('fp25d-renderer: exponential fog monotonicity, raycast wall hit vs doorway', () => {
  assert.ok(computeFogFactor(0, 0.09) === 1)
  assert.ok(computeFogFactor(5, 0.09) > computeFogFactor(15, 0.09))
  assert.ok(computeFogFactor(15, 0.09) > computeFogFactor(40, 0.09))

  const room = createRoom()
  // Looking straight north at solid house wall (x=26.5, z=33) from (26.5, 38.5)
  const wallHit = raycastColumn(room, 26.5, 38.5, 0, -1)
  assert.equal(wallHit.hit, true)
  assert.ok(wallHit.dist > 4 && wallHit.dist < 6, `expected ~4.5m wall hit, got ${wallHit.dist}`)

  // Looking through the front window (x=28.5, z=33 is open at y=5..6 with sill/lintel)
  const winRay = raycastColumn(room, 28.5, 38.5, 0, -1)
  assert.equal(winRay.hit, true)
  assert.ok(winRay.dist > 14 && winRay.lintel !== null, `window ray should pass through to back wall with lintel, got dist=${winRay.dist}`)

  // Looking through the open front doorway (x=31.5, z=33 is air, back wall at z=22)
  const doorRay = raycastColumn(room, 31.5, 38.5, 0, -1)
  assert.equal(doorRay.hit, true)
  assert.ok(doorRay.dist > 14, `doorway ray should pass through to back wall (~15.5m), got ${doorRay.dist}`)

  // Outside-base ray looking back west into base must hit base wall instead of exiting immediately [M5]
  const wallRoom = createRoom()
  wallRoom.run({cmd: 'block.set', x: 62, y: 5, z: 31, block: 'stone'})
  const outsideRay = raycastColumn(wallRoom, 66.5, 31.5, -1, 0)
  assert.equal(outsideRay.hit, true, 'ray from outside base toward base wall must hit wall')
  assert.equal(outsideRay.mx, 62)
  assert.equal(outsideRay.mz, 31)
})

test('fp25d-renderer: Z-buffer clips billboard behind wall and draws billboard in front', () => {
  const room = createRoom()
  // Solid house wall stands at z=33 (x=24..29). Place player at (26.5, 37.5) looking north (yaw=0).
  const behindSnap = {
    room, theme: 'arcane', player: {x: 26.5, z: 37.5}, yaw: 0, pitch: 0,
    bots: [{id: 1, state: 'WORK', x: 26.5, z: 28.5, yaw: 0, job: {title: 'Hidden', progress: 0.5}}],
    foes: [],
  }
  const sheetBehind = makeSheet(100, 34)
  const metaBehind = renderFp25D(sheetBehind, behindSnap, {timeSec: 0, action: 'idle', actionTimer: 0, reduced: true})
  assert.equal(metaBehind.visibleEntities, 0, 'sprite behind wall must be occluded by Z-buffer')
  assert.equal(metaBehind.targetEntity, null, 'pickCenterEntity must not target hidden entity behind wall')
  assert.ok(!sheetBehind.text().includes('[E] Hidden'), 'hidden entity prompt must not appear in fp25d')

  const sheetBehind2d = makeSheet(100, 34)
  const metaBehind2d = renderFp2D(sheetBehind2d, behindSnap, {timeSec: 0, action: 'idle', actionTimer: 0, reduced: true})
  assert.equal(metaBehind2d.visibleEntities, 0, 'fp2d must not draw entity behind solid wall')
  assert.equal(metaBehind2d.targetEntity, null, 'fp2d must not target hidden entity behind wall')

  // Single-height gold block at y=4 (air at y=5) must appear in lowSpans and render visibly
  const goldRoom = createRoom()
  goldRoom.run({cmd: 'block.set', x: 31, y: 4, z: 39, block: 'gold'})
  const lowRay = raycastColumn(goldRoom, 31.5, 42.5, 0, -1)
  assert.ok(lowRay.lowSpans.length >= 1 && lowRay.lowSpans[0].id === 9, 'isolated y=4 gold block must appear in lowSpans')
  const goldSheet = makeSheet(100, 34)
  renderFp25D(goldSheet, {room: goldRoom, theme: 'arcane', player: {x: 31.5, z: 42.5}, yaw: 0, pitch: 0, bots: [], foes: []}, {timeSec: 0, action: 'idle', actionTimer: 0, reduced: true})
  const hasGoldCell = goldSheet.inks.some(row => row.some(ink => ink && ink.startsWith('#') && parseInt(ink.slice(1, 3), 16) > 120 && parseInt(ink.slice(3, 5), 16) > 80 && parseInt(ink.slice(5, 7), 16) < 80))
  assert.ok(hasGoldCell, 'isolated y=4 gold block must render gold cells in fp25d')

  const frontSnap = {
    ...behindSnap,
    bots: [{id: 2, state: 'WORK', x: 26.5, z: 34.5, yaw: 0, job: {title: 'Visible', progress: 0.75}}],
  }
  const sheetFront = makeSheet(100, 34)
  const metaFront = renderFp25D(sheetFront, frontSnap, {timeSec: 0, action: 'cast', actionTimer: 0.3, reduced: false})
  assert.equal(metaFront.visibleEntities, 1, 'sprite in front of wall must render')
  assert.ok(sheetFront.text().includes('[###.]'), 'spatial progress bar should render above visible bot')
  assert.ok(sheetFront.text().includes('[E] Visible'), 'interaction prompt should render for target entity')
})

test('fp2d: step-grid movement blocks at walls, walks through doorway, and sleeps when idle', () => {
  const room = createRoom()
  // Facing north at doorway (31.5, 34.5) -> can step into house
  const intoDoor = stepGridMove(room, {x: 31.5, z: 34.5}, 0, 'forward')
  assert.equal(intoDoor.moved, true)
  assert.equal(intoDoor.blocked, false)
  assert.equal(Math.floor(intoDoor.z), 33)

  // Facing north at solid wall (26.5, 34.5) -> blocked by z=33 wall
  const hitWall = stepGridMove(room, {x: 26.5, z: 34.5}, 0, 'forward')
  assert.equal(hitWall.moved, false)
  assert.equal(hitWall.blocked, true)
  assert.equal(hitWall.z, 34.5)

  // Turn left 90 deg and 45 deg
  assert.ok(Math.abs(stepGridMove(room, {x: 31.5, z: 34.5}, 0, 'turnLeft').yaw - Math.PI / 2) < 1e-6)
  assert.ok(Math.abs(stepGridMove(room, {x: 31.5, z: 34.5}, 0, 'turnRight', {fineTurn: true}).yaw + Math.PI / 4) < 1e-6)

  // Diagonal step-grid must not clip across blocked corner cells
  const cornerRoom = createRoom()
  cornerRoom.run({cmd: 'block.set', x: 41, y: 4, z: 40, block: 'stone'})
  cornerRoom.run({cmd: 'block.set', x: 40, y: 4, z: 39, block: 'stone'})
  const diag = stepGridMove(cornerRoom, {x: 40.5, z: 40.5}, -Math.PI / 4, 'forward')
  assert.equal(diag.blocked, true, 'diagonal move across blocked corners must be rejected')
  assert.equal(diag.moved, false)
  assert.equal(diag.x, 40.5)
  assert.equal(diag.z, 40.5)

  // Outside-base player coordinates with worldBounds must NOT teleport back into [1..62]
  const outside = stepGridMove(room, {x: 80.5, z: 80.5}, 0, 'forward', {worldBounds: {minX: -120, maxX: 180, minZ: -120, maxZ: 180}})
  assert.equal(outside.moved, true)
  assert.equal(outside.x, 80.5)
  assert.equal(outside.z, 79.5)

  // Mode normalization & cycling
  assert.equal(normalizeViewMode('2.5d'), 'fp25d')
  assert.equal(normalizeViewMode('2d'), 'fp2d')
  assert.equal(normalizeViewMode('map'), 'topdown')
  assert.equal(cycleViewMode('fp25d'), 'fp2d')
  assert.equal(cycleViewMode('fp2d'), 'topdown')
  assert.equal(cycleViewMode('topdown'), 'fp25d')

  // Render fp2d
  const sheet = makeSheet(100, 34)
  const meta = renderFp2D(sheet, {room, theme: 'steampunk', player: {x: 31.5, z: 36.5}, yaw: 0, bots: [], foes: []}, {timeSec: 0, action: 'idle', actionTimer: 0, reduced: true})
  assert.equal(meta.viewMode, 'fp2d')
  assert.equal(meta.zBufCols, 0)

  // Idle sleep check in stage2d
  const ops = []
  const ctx = new Proxy({}, {
    get(_t, p) {
      if (p === 'measureText') return s => ({width: String(s).length * 7})
      return (...a) => ops.push([String(p), a])
    },
    set() { return true },
  })
  let rafCb = null
  const prevRaf = globalThis.requestAnimationFrame, prevCaf = globalThis.cancelAnimationFrame
  globalThis.requestAnimationFrame = cb => { rafCb = cb; return 1 }
  globalThis.cancelAnimationFrame = () => { rafCb = null }
  try {
    const stage = createFallback2DStage({
      canvas: {width: 0, height: 0, getContext: () => ctx, getBoundingClientRect: () => ({left: 0, top: 0})},
      THREE: fakeThree(),
      initialViewMode: 'fp2d',
    })
    stage.set2dSnapshot({level: 'base', room, player: {x: 31.5, z: 38.5}, yaw: 0, bots: [], foes: []})
    stage.start()
    const first = stage.getFpState().redrawCount
    const t0 = performance.now()
    // Pump 10 frames resubmitting equivalent snapshots every frame (like main.js does) -> must sleep!
    for (let i = 1; i <= 10; i++) {
      stage.set2dSnapshot({level: 'base', room, player: {x: 31.5, z: 38.5}, yaw: 0, bots: [], foes: []})
      rafCb?.(t0 + i * 100)
    }
    const afterIdle = stage.getFpState()
    assert.equal(afterIdle.sleeping, true, 'idle fp2d should sleep even with identical per-frame set2dSnapshot calls')
    assert.ok(afterIdle.redrawCount <= first + 1, `expected <= ${first + 1} redraws while idle, got ${afterIdle.redrawCount}`)
    stage.stop()
  } finally {
    globalThis.requestAnimationFrame = prevRaf
    globalThis.cancelAnimationFrame = prevCaf
  }
})

test('decoupled 2D-plane pickCenterEntity matches renderer frustum and guard resets cleanly', () => {
  const room = createRoom()
  const snap = {room, player: {x: 31.5, z: 40.5}, yaw: 0, bots: [{id: 7, state: 'WORK', x: 31.5, z: 36.5, job: {title: 'Target Bot'}}], foes: []}
  const ent = pickCenterEntity(snap)
  assert.ok(ent && ent.name === 'Target Bot')
  assert.ok(Math.abs(ent.dist - 4) < 0.01)
  assert.equal(pickCenterEntity({...snap, yaw: Math.PI}), null)

  // Exact Codex Round 2 repro [M4]: wide off-center lamp outside frustum must NOT be targeted
  room.run({cmd: 'thing.put', id: 'side-lamp', item: 'lamp', seed: 1, detail: 'draft', x: 28, y: 4, z: 27.5, yaw: 0})
  const wideSnap = {room, theme: 'arcane', player: {x: 20.5, z: 35.5}, yaw: 0, pitch: 0, bots: [], foes: []}
  const m25 = renderFp25D(makeSheet(100, 34), wideSnap, {timeSec: 0, action: 'idle', actionTimer: 0, reduced: true})
  const m2d = renderFp2D(makeSheet(100, 34), wideSnap, {timeSec: 0, action: 'idle', actionTimer: 0, reduced: true})
  assert.equal(m25.visibleEntities, 0)
  assert.equal(m25.targetEntity, null)
  assert.equal(m2d.visibleEntities, 0)
  assert.equal(m2d.targetEntity, null)
  assert.equal(pickCenterEntity(wideSnap), null)

  // Outside-base ray at exact upper boundary x=64 casting west hits cell (63,20) [L1]
  const edgeRoom = createRoom()
  edgeRoom.run({cmd: 'block.set', x: 63, y: 5, z: 20, block: 'stone'})
  const edgeRay = raycastColumn(edgeRoom, 64, 20.5, -1, 0)
  assert.equal(edgeRay.hit, true, 'ray starting at exact upper boundary x=64 must hit cell (63,20)')
  assert.equal(edgeRay.mx, 63)
  assert.equal(edgeRay.mz, 20)
  const farEdgeRay = raycastColumn(edgeRoom, 65, 20.5, -1, 0)
  assert.equal(farEdgeRay.hit, true)
  assert.ok(Math.abs(farEdgeRay.dist - 1) < 0.05)

  // Unknown bot job progress must remain null (never coerced to 0%) [M3]
  const entsNull = collectBaseEntities({room, bots: [{id: 9, state: 'WORK', x: 31.5, z: 36.5, job: {title: 'Live', progress: null}}], foes: []})
  assert.equal(entsNull.find(e => e.id === 'bot-9')?.progress, null)

  // Guard hold releases cleanly via clearAction [L3]
  const ctx = new Proxy({}, {get(_t, p) { return p === 'measureText' ? s => ({width: String(s).length * 7}) : () => {} }, set() { return true }})
  const stage = createFallback2DStage({canvas: {width: 0, height: 0, getContext: () => ctx, getBoundingClientRect: () => ({left: 0, top: 0})}, THREE: fakeThree(), initialViewMode: 'fp25d'})
  stage.triggerAction('guard', {hold: true, duration: 0})
  assert.equal(stage.getFpState().action, 'guard')
  stage.clearAction('guard')
  assert.equal(stage.getFpState().action, 'idle')

  // FP2D snapped-yaw interaction parity: player yaw 20°, bot at bearing 40°, dist 4 -> invisible & untargetable [M2]
  const emptyRoom = createRoom()
  for (let z = 20; z <= 45; z++) for (let x = 20; x <= 45; x++) {
    emptyRoom.blocks[(4 * 64 + z) * 64 + x] = 0
    emptyRoom.blocks[(5 * 64 + z) * 64 + x] = 0
  }
  const yaw20 = (20 * Math.PI) / 180
  const bear40 = (40 * Math.PI) / 180
  const fp2dSnap = {
    room: emptyRoom, theme: 'arcane', player: {x: 32, z: 36}, yaw: yaw20, pitch: 0,
    bots: [{id: 1, state: 'WORK', x: 32 - Math.sin(bear40) * 4, z: 36 - Math.cos(bear40) * 4, job: {title: 'Off'}}],
    foes: [],
  }
  const mFp2d = renderFp2D(makeSheet(100, 34), fp2dSnap, {timeSec: 0, action: 'idle', actionTimer: 0, reduced: true})
  assert.equal(mFp2d.visibleEntities, 0)
  assert.equal(mFp2d.targetEntity, null)
  assert.equal(pickCenterEntity(fp2dSnap, {viewMode: 'fp2d'}), null)
  const stage2dFp = createFallback2DStage({canvas: {width: 0, height: 0, getContext: () => ctx, getBoundingClientRect: () => ({left: 0, top: 0})}, THREE: fakeThree(), initialViewMode: 'fp2d'})
  stage2dFp.set2dSnapshot({level: 'base', ...fp2dSnap})
  stage2dFp.draw()
  assert.equal(stage2dFp.pickCenterEntity(), null, 'stage.pickCenterEntity() must match rendered fp2d visibility')

  // P2-3: Shared FP2D grid traversal & elevation parity between renderFp2D and pickFp2DBlock
  const diagRoom = createRoom()
  for (let y = 4; y <= 7; y++) for (let z = 36; z <= 45; z++) for (let x = 28; x <= 35; x++) diagRoom.blocks[(y * 64 + z) * 64 + x] = 0
  diagRoom.run({cmd: 'block.set', x: 31, y: 5, z: 41, block: 'stone'})
  diagRoom.run({cmd: 'block.set', x: 30, y: 5, z: 41, block: 'stone'})
  const diagSnap = {room: diagRoom, theme: 'arcane', player: {x: 31.5, y: 4, z: 42.5}, yaw: Math.PI / 4, pitch: 0, bots: [], foes: []}
  const diagMeta = renderFp2D(makeSheet(100, 34), diagSnap, {timeSec: 0, action: 'idle', actionTimer: 0, reduced: true})
  const diagPick = pickFp2DBlock(diagRoom, diagSnap.player, diagSnap.yaw, 6)
  assert.deepEqual({x: diagMeta.centerBlock?.x, y: diagMeta.centerBlock?.y, z: diagMeta.centerBlock?.z}, {x: 30, y: 5, z: 41})
  assert.deepEqual({x: diagPick?.x, y: diagPick?.y, z: diagPick?.z}, {x: 30, y: 5, z: 41})

  const elevRoom = createRoom()
  for (let y = 4; y <= 7; y++) for (let z = 36; z <= 45; z++) for (let x = 28; x <= 35; x++) elevRoom.blocks[(y * 64 + z) * 64 + x] = 0
  elevRoom.run({cmd: 'block.set', x: 31, y: 5, z: 40, block: 'stone'})
  elevRoom.run({cmd: 'block.set', x: 31, y: 6, z: 38, block: 'stone'})
  const elevSnap = {room: elevRoom, theme: 'arcane', player: {x: 31.5, y: 5, z: 42.5}, yaw: (20 * Math.PI) / 180, pitch: 0, bots: [], foes: []}
  const elevMeta = renderFp2D(makeSheet(100, 34), elevSnap, {timeSec: 0, action: 'idle', actionTimer: 0, reduced: true})
  const elevPick = pickFp2DBlock(elevRoom, elevSnap.player, elevSnap.yaw, 6)
  assert.deepEqual({x: elevMeta.centerBlock?.x, y: elevMeta.centerBlock?.y, z: elevMeta.centerBlock?.z}, {x: 31, y: 5, z: 40})
  assert.deepEqual({x: elevPick?.x, y: elevPick?.y, z: elevPick?.z}, {x: 31, y: 5, z: 40})

  // P2-3 (Round 8): Elevated wall at Y=6 blocks entry, LOS, FP2D and FP25D visibility when player is at Y=5
  const occRoom = createRoom()
  for (let y = 4; y <= 8; y++) for (let z = 36; z <= 45; z++) for (let x = 28; x <= 35; x++) occRoom.blocks[(y * 64 + z) * 64 + x] = 0
  occRoom.run({cmd: 'block.set', x: 31, y: 6, z: 41, block: 'stone'})
  const occSnap = {
    room: occRoom, theme: 'arcane', player: {x: 31.5, y: 5, z: 42.5}, yaw: 0, pitch: 0,
    bots: [{id: 7, state: 'WORK', x: 31.5, z: 39.5, job: {title: 'BehindWall'}}], foes: [],
  }
  const moveRes = stepGridMove(occRoom, occSnap.player, 0, 'forward')
  assert.equal(moveRes.blocked, true, 'elevated wall at Y=6 must block stepGridMove at player Y=5')
  assert.equal(moveRes.moved, false)
  assert.equal(hasLineOfSight(occRoom, 31.5, 42.5, 31.5, 39.5, 5), false, 'LOS at baseY=5 must be blocked by Y=6 wall')
  assert.equal(renderFp2D(makeSheet(100, 34), occSnap, {timeSec: 0, action: 'idle', actionTimer: 0, reduced: true}).visibleEntities, 0)
  assert.equal(pickCenterEntity(occSnap, {viewMode: 'fp2d'}), null)
  assert.equal(renderFp25D(makeSheet(100, 34), occSnap, {timeSec: 0, action: 'idle', actionTimer: 0, reduced: true}).visibleEntities, 0)

  // P2-4 (Round 8): Elevation-only player.y change wakes sleeping FP2D stage2d loop
  let rafCb = null
  const origRaf = globalThis.requestAnimationFrame, origCancel = globalThis.cancelAnimationFrame
  globalThis.requestAnimationFrame = cb => { rafCb = cb; return 1 }
  globalThis.cancelAnimationFrame = () => { rafCb = null }
  try {
    const elevStage = createFallback2DStage({canvas: {width: 0, height: 0, getContext: () => ctx, getBoundingClientRect: () => ({left: 0, top: 0})}, THREE: fakeThree(), initialViewMode: 'fp2d'})
    elevStage.set2dSnapshot({level: 'base', ...occSnap, player: {x: 31.5, y: 4, z: 42.5}, bots: []})
    elevStage.start()
    const t0 = performance.now()
    rafCb?.(t0 + 100); rafCb?.(t0 + 200)
    assert.equal(elevStage.getFpState().sleeping, true)
    const beforeRedraws = elevStage.getFpState().redrawCount
    elevStage.set2dSnapshot({player: {x: 31.5, y: 5, z: 42.5}})
    rafCb?.(t0 + 300)
    assert.equal(elevStage.getFpState().sleeping, false, 'player.y change must wake FP2D loop')
    assert.ok(elevStage.getFpState().redrawCount > beforeRedraws, 'player.y change must trigger redraw')
    elevStage.stop()
  } finally {
    globalThis.requestAnimationFrame = origRaf
    globalThis.cancelAnimationFrame = origCancel
  }

  // P2 (Round 9): Full 20-layer elevation (Y=15/Y=16), minimap elevation parity, and 4.999 -> 5.000 floor wake
  const hiRoom = createRoom()
  for (let y = 14; y <= 18; y++) for (let z = 36; z <= 45; z++) for (let x = 28; x <= 35; x++) hiRoom.blocks[(y * 64 + z) * 64 + x] = 0
  hiRoom.run({cmd: 'block.set', x: 31, y: 16, z: 41, block: 'stone'})
  const hiSnap = {room: hiRoom, theme: 'arcane', player: {x: 31.5, y: 15, z: 42.5}, yaw: 0, pitch: 0, bots: [{id: 8, state: 'WORK', x: 31.5, z: 39.5, job: {title: 'HiBot'}}], foes: []}
  assert.equal(stepGridMove(hiRoom, hiSnap.player, 0, 'forward').blocked, true, 'Y=16 wall must block stepGridMove at Y=15')
  assert.deepEqual([pickFp2DBlock(hiRoom, hiSnap.player, 0, 6)?.x, pickFp2DBlock(hiRoom, hiSnap.player, 0, 6)?.y, pickFp2DBlock(hiRoom, hiSnap.player, 0, 6)?.z], [31, 16, 41])
  assert.equal(hasLineOfSight(hiRoom, 31.5, 42.5, 31.5, 39.5, 15), false)
  assert.equal(renderFp2D(makeSheet(100, 34), hiSnap, {timeSec: 0, action: 'idle', actionTimer: 0, reduced: true}).visibleEntities, 0)
  assert.equal(renderFp25D(makeSheet(100, 34), hiSnap, {timeSec: 0, action: 'idle', actionTimer: 0, reduced: true}).visibleEntities, 0)

  const mmRoom = createRoom()
  for (let y = 4; y <= 7; y++) for (let z = 36; z <= 45; z++) for (let x = 28; x <= 35; x++) mmRoom.blocks[(y * 64 + z) * 64 + x] = 0
  mmRoom.run({cmd: 'block.set', x: 31, y: 4, z: 41, block: 'stone'})
  mmRoom.run({cmd: 'block.set', x: 31, y: 6, z: 40, block: 'stone'})
  const mmSheet = makeSheet(100, 34)
  const mmBox = drawMinimap(mmSheet, {room: mmRoom, player: {x: 31.5, y: 5, z: 42.5}, yaw: 0}, {dim: '#555', minimapWall: '#0f0'}, 100, 34, () => ({fx: 0, fz: -1}))
  const mmMidC = mmBox.x + 1 + Math.floor((mmBox.w - 2) / 2), mmMidR = mmBox.y + 1 + Math.floor((mmBox.h - 2) / 2)
  assert.notEqual(mmSheet.buf[mmMidR - 1]?.[mmMidC], '#', 'Y=4 wall below feet must not appear as wall at Y=5')
  assert.equal(mmSheet.buf[mmMidR - 2]?.[mmMidC], '#', 'Y=6 wall at eye level must appear as wall at Y=5')

  let rafCb2 = null
  const origRaf2 = globalThis.requestAnimationFrame, origCancel2 = globalThis.cancelAnimationFrame
  globalThis.requestAnimationFrame = cb => { rafCb2 = cb; return 2 }
  globalThis.cancelAnimationFrame = () => { rafCb2 = null }
  try {
    const flStage = createFallback2DStage({canvas: {width: 0, height: 0, getContext: () => ctx, getBoundingClientRect: () => ({left: 0, top: 0})}, THREE: fakeThree(), initialViewMode: 'fp2d'})
    flStage.set2dSnapshot({level: 'base', ...occSnap, player: {x: 31.5, y: 4.999, z: 42.5}, bots: []})
    flStage.start()
    const t0 = performance.now()
    rafCb2?.(t0 + 100); rafCb2?.(t0 + 200)
    assert.equal(flStage.getFpState().sleeping, true)
    assert.equal(flStage.getFpState().centerBlock, null)
    const before = flStage.getFpState().redrawCount
    flStage.set2dSnapshot({player: {x: 31.5, y: 5.0, z: 42.5}})
    rafCb2?.(t0 + 300)
    assert.equal(flStage.getFpState().sleeping, false, '4.999 -> 5.000 must wake FP2D loop')
    assert.ok(flStage.getFpState().redrawCount > before)
    assert.deepEqual([flStage.getFpState().centerBlock?.x, flStage.getFpState().centerBlock?.y, flStage.getFpState().centerBlock?.z], [31, 6, 41])
    flStage.stop()
  } finally {
    globalThis.requestAnimationFrame = origRaf2
    globalThis.cancelAnimationFrame = origCancel2
  }

  // P2 (Round 10): Fractional-height stepGridMove collision matches walk() full 1.75-block player height
  const fracRoom = createRoom()
  for (let y = 4; y <= 18; y++) for (let z = 36; z <= 45; z++) for (let x = 28; x <= 35; x++) fracRoom.blocks[(y * 64 + z) * 64 + x] = 0
  fracRoom.run({cmd: 'block.set', x: 31, y: 6, z: 41, block: 'stone'})
  for (const fy of [4.5, 4.999]) {
    assert.equal(stepGridMove(fracRoom, {x: 31.5, y: fy, z: 42.5}, 0, 'forward').blocked, true, `Y=${fy} must collide with Y=6 block`)
  }
  fracRoom.run({cmd: 'block.set', x: 31, y: 17, z: 41, block: 'stone'})
  assert.equal(stepGridMove(fracRoom, {x: 31.5, y: 15.5, z: 42.5}, 0, 'forward').blocked, true, 'Y=15.5 must collide with Y=17 block')
})
