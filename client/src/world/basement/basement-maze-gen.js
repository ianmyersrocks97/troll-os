// Pure zero-THREE deterministic Procedural Round-Evolving Maze generator,
// Persistent 3x3 Main Basement Center hub state machine, and HIVE v4 mutation engine.
// Shared identically by browser WebGL2 (basement-maze-3d.js) and plain Node unit tests.

export const MAZE_CELL_SIZE = 5.4
export const HUB_HALF_CELLS = 1
export const HUB_HALF_WORLD = (HUB_HALF_CELLS + 0.5) * MAZE_CELL_SIZE // 8.1m
export const HUB_INNER_HALF_X = 7.2
export const HUB_INNER_HALF_Z = 6.2
export const DOOR_HALF_WIDTH = 1.05
export const DOOR_HEIGHT = 2.32

export const HUB_STATES = Object.freeze({
  INTERMISSION: 'INTERMISSION',
  ACTIVE_ROUND: 'ACTIVE_ROUND',
  EXTRACTION_RETURN: 'EXTRACTION_RETURN',
})

export const TILE_TYPES = Object.freeze({
  STRAIGHT: 'STRAIGHT',
  CORNER: 'CORNER',
  T_JUNCTION: 'T_JUNCTION',
  CROSS: 'CROSS',
  DEAD_END: 'DEAD_END',
  OBJECTIVE_ROOM: 'OBJECTIVE_ROOM',
})

export const CARDINAL_DIRS = Object.freeze(['N', 'E', 'S', 'W'])

export const DIR_DELTA = Object.freeze({
  N: Object.freeze({dx: 0, dz: -1, opp: 'S', hubWallZ: -7.0, doorX: 0, doorZ: -7.0, vestFrom: [0, -7.0], vestTo: [0, -8.1]}),
  S: Object.freeze({dx: 0, dz: 1, opp: 'N', hubWallZ: 7.0, doorX: 0, doorZ: 7.0, vestFrom: [0, 7.0], vestTo: [0, 8.1]}),
  E: Object.freeze({dx: 1, dz: 0, opp: 'W', hubWallX: 8.0, doorX: 8.0, doorZ: 0, vestFrom: [8.0, 0], vestTo: [8.1, 0]}),
  W: Object.freeze({dx: -1, dz: 0, opp: 'E', hubWallX: -8.0, doorX: -8.0, doorZ: 0, vestFrom: [-8.0, 0], vestTo: [-8.1, 0]}),
})

export const CARDINAL_DOORS = Object.freeze({
  N: Object.freeze({dir: 'N', portalGx: 0, portalGz: -2, hubX: 0, hubZ: -7.0, yaw: 0}),
  S: Object.freeze({dir: 'S', portalGx: 0, portalGz: 2, hubX: 0, hubZ: 7.0, yaw: Math.PI}),
  E: Object.freeze({dir: 'E', portalGx: 2, portalGz: 0, hubX: 8.0, hubZ: 0, yaw: -Math.PI * 0.5}),
  W: Object.freeze({dir: 'W', portalGx: -2, portalGz: 0, hubX: -8.0, hubZ: 0, yaw: Math.PI * 0.5}),
})

export const cellKey = (gx, gz) => `${gx},${gz}`
export const parseCellKey = k => {
  const [x, z] = k.split(',').map(Number)
  return {gx: x, gz: z}
}
export const isHubCell = (gx, gz) => Math.abs(gx) <= HUB_HALF_CELLS && Math.abs(gz) <= HUB_HALF_CELLS
export const gridToWorld = (gx, gz) => ({x: gx * MAZE_CELL_SIZE, z: gz * MAZE_CELL_SIZE})
export const worldToGrid = (x, z) => ({gx: Math.round(x / MAZE_CELL_SIZE), gz: Math.round(z / MAZE_CELL_SIZE)})

export function hashSeed(runSeed, roundIndex) {
  let h = (Math.imul((runSeed | 0) ^ 0x9e3779b9, 0x85ebca6b) + Math.imul((roundIndex | 0) + 17, 0xc2b2ae35)) | 0
  h = Math.imul(h ^ (h >>> 15), 0x2c1b3c6d)
  h = Math.imul(h ^ (h >>> 12), 0x297a2d39)
  return (h ^ (h >>> 15)) >>> 0
}

function mulberry32(seed) {
  let a = seed >>> 0
  return () => {
    a |= 0; a = (a + 0x6d2b79f5) | 0
    let t = Math.imul(a ^ (a >>> 15), 1 | a)
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296
  }
}

export function escalationForRound(roundIndex = 1, perfCap = 52) {
  const r = Math.max(1, Math.floor(roundIndex))
  const outerRadius = Math.min(5, 2 + Math.floor((r - 1) / 2))
  const cellBudget = Math.min(perfCap, 14 + (r - 1) * 5)
  const activeDoorCount = Math.min(4, r === 1 ? 2 : r === 2 ? 2 : r === 3 ? 3 : 4)
  const braidChance = Math.min(0.46, 0.20 + (r - 1) * 0.045)
  const corridorWidth = Math.max(2.9, 3.85 - (r - 1) * 0.14)
  const elevationRange = r < 3 ? 0.0 : Math.min(0.28, (r - 2) * 0.07)
  const objectiveCount = Math.min(3, 1 + Math.floor((r - 1) / 2))
  return {roundIndex: r, outerRadius, cellBudget, activeDoorCount, braidChance, corridorWidth, elevationRange, objectiveCount}
}

// HIVE v4 compounding wall-state & anti-staleness mutation selector
export function selectHiveV4Mutations(roundIndex, rng, prevTelemetry = null, kidMode = false) {
  const r = Math.max(1, Math.floor(roundIndex))
  const stack = ['damp_concrete']
  if (r >= 2) stack.push('rusted_industrial')
  if (r >= 3) stack.push('warped_displacement')
  if (r >= 4) stack.push('heavy_volumetric_flicker')
  if (r >= 5) stack.push('abyssal_overdrive')

  const wallTint = kidMode
    ? (r >= 4 ? '#8da3b8' : r >= 2 ? '#98a6b2' : '#9aa6b0')
    : (r >= 5 ? '#7a5a6e' : r >= 4 ? '#5e6b78' : r >= 3 ? '#7c6556' : r >= 2 ? '#8a6b54' : '#858b92')
  const floorTint = kidMode
    ? '#6c7c8c'
    : (r >= 5 ? '#483b4a' : r >= 2 ? '#5a4e48' : '#586068')

  const displacementBoost = r >= 3 ? Math.min(1.85, 1.15 + (r - 3) * 0.22) : 1.0
  const fogDensityScale = kidMode ? 1.0 : (r >= 4 ? Math.min(1.75, 1.28 + (r - 4) * 0.16) : 1.0 + (r - 1) * 0.08)
  const flickerEnabled = !kidMode && r >= 4
  const lightTint = kidMode ? '#a8d8ff' : (r >= 5 ? '#c668ff' : r >= 4 ? '#ff8a48' : r >= 2 ? '#ffb464' : '#ffd898')

  const favoredDoors = []
  const favoredCells = []
  if (prevTelemetry?.doorUsage) {
    for (const [d, count] of Object.entries(prevTelemetry.doorUsage)) {
      if (count > 0 && CARDINAL_DIRS.includes(d)) favoredDoors.push({dir: d, count})
    }
    favoredDoors.sort((a, b) => b.count - a.count)
  }
  if (prevTelemetry?.cellDwellMs) {
    for (const [k, ms] of Object.entries(prevTelemetry.cellDwellMs)) {
      if (ms > 0) favoredCells.push({key: k, ms})
    }
    favoredCells.sort((a, b) => b.ms - a.ms)
  }
  const sealedFavoredDoor = favoredDoors[0]?.dir || null
  const antiStalenessTargets = favoredCells.slice(0, 4).map(c => c.key)
  const rngSeedNote = Math.floor(rng() * 1000)

  const summary = stack.join(' -> ') + (antiStalenessTargets.length ? ` | anti-stale:${antiStalenessTargets.length}` : '')

  return {
    stack,
    wallTint,
    floorTint,
    displacementBoost,
    fogDensityScale,
    flickerEnabled,
    lightTint,
    sealedFavoredDoor,
    antiStalenessTargets,
    mutationTag: `HIVE-v4-R${r}-${rngSeedNote}`,
    summary,
  }
}

function chooseActiveDoors(count, rng, sealedFavoredDoor) {
  let pool = CARDINAL_DIRS.slice()
  // Anti-staleness: bias away from last round's most-used door when fewer than 4 doors open
  if (sealedFavoredDoor && count < 4) {
    pool = pool.filter(d => d !== sealedFavoredDoor)
  }
  // Fisher-Yates shuffle with deterministic rng
  for (let i = pool.length - 1; i > 0; i--) {
    const j = Math.floor(rng() * (i + 1))
    const tmp = pool[i]; pool[i] = pool[j]; pool[j] = tmp
  }
  const chosen = pool.slice(0, Math.min(count, pool.length))
  // Always keep deterministic canonical order
  return CARDINAL_DIRS.filter(d => chosen.includes(d))
}

function classifyTile(openDirs, isObjective) {
  if (isObjective) return TILE_TYPES.OBJECTIVE_ROOM
  const n = openDirs.length
  if (n <= 1) return TILE_TYPES.DEAD_END
  if (n === 2) {
    const [a, b] = openDirs
    if ((a === 'N' && b === 'S') || (a === 'E' && b === 'W')) return TILE_TYPES.STRAIGHT
    return TILE_TYPES.CORNER
  }
  if (n === 3) return TILE_TYPES.T_JUNCTION
  return TILE_TYPES.CROSS
}

export function verifyMazeConnectivity(layout) {
  const cells = layout.cells
  const hubDoors = layout.activeDoors || []
  const errors = []

  for (const k of Object.keys(cells)) {
    const {gx, gz} = parseCellKey(k)
    if (isHubCell(gx, gz)) errors.push(`Outer cell overlaps 3x3 hub: ${k}`)
  }

  // BFS from hub (0,0) across active doors
  const dist = new Map()
  const queue = []
  for (const dir of hubDoors) {
    const d = CARDINAL_DOORS[dir]
    const pk = cellKey(d.portalGx, d.portalGz)
    if (!cells[pk]) {
      errors.push(`Missing portal cell for active door ${dir}: ${pk}`)
      continue
    }
    if (!dist.has(pk)) {
      dist.set(pk, 1)
      queue.push(pk)
    }
  }

  while (queue.length > 0) {
    const curKey = queue.shift()
    const cur = cells[curKey]
    const cd = dist.get(curKey)
    for (const dir of cur.openDirs) {
      if (cur.hubLink === dir) continue
      const nd = DIR_DELTA[dir]
      const nk = cellKey(cur.gx + nd.dx, cur.gz + nd.dz)
      if (!cells[nk]) continue
      if (!dist.has(nk)) {
        dist.set(nk, cd + 1)
        queue.push(nk)
      }
    }
  }

  const allKeys = Object.keys(cells)
  const unreachable = allKeys.filter(k => !dist.has(k))
  if (unreachable.length > 0) errors.push(`Unreachable outer cells: ${unreachable.join(', ')}`)
  for (const ok of layout.objectiveKeys || []) {
    if (!dist.has(ok)) errors.push(`Unreachable objective room: ${ok}`)
    // Confirm symmetric return path to hub (undirected edge invariant)
    const c = cells[ok]
    if (c) {
      for (const dir of c.openDirs) {
        if (c.hubLink === dir) continue
        const nd = DIR_DELTA[dir]
        const nb = cells[cellKey(c.gx + nd.dx, c.gz + nd.dz)]
        if (nb && !nb.openDirs.includes(nd.opp)) {
          errors.push(`Asymmetric passage between ${ok} (${dir}) and neighbor`)
        }
      }
    }
  }
  for (const sp of layout.spawnPoints || []) {
    if (!dist.has(sp.key)) errors.push(`Unreachable spawn point: ${sp.key}`)
  }

  return {
    ok: errors.length === 0,
    reachableCount: dist.size,
    totalOuterCells: allKeys.length,
    maxDistance: dist.size ? Math.max(...dist.values()) : 0,
    distances: Object.fromEntries(dist.entries()),
    errors,
  }
}

export function generateBasementMaze({
  runSeed = 101,
  roundIndex = 1,
  prevTelemetry = null,
  kidMode = false,
  perfCap = 52,
} = {}) {
  const esc = escalationForRound(roundIndex, perfCap)
  const seed = hashSeed(runSeed, esc.roundIndex)
  const rng = mulberry32(seed)
  const mutations = selectHiveV4Mutations(esc.roundIndex, rng, prevTelemetry, kidMode)
  const antiSet = new Set(mutations.antiStalenessTargets)

  const activeDoors = chooseActiveDoors(esc.activeDoorCount, rng, mutations.sealedFavoredDoor)
  const cells = {}
  const addCell = (gx, gz, hubLink = null) => {
    const k = cellKey(gx, gz)
    if (!cells[k]) {
      cells[k] = {
        key: k,
        gx,
        gz,
        wx: gx * MAZE_CELL_SIZE,
        wz: gz * MAZE_CELL_SIZE,
        openSet: new Set(),
        openDirs: [],
        hubLink,
        elevation: 0,
        isObjective: false,
        isAmbushAlcove: antiSet.has(k),
        wasCamped: antiSet.has(k),
        tileType: TILE_TYPES.DEAD_END,
      }
    }
    if (hubLink) {
      cells[k].hubLink = hubLink
      cells[k].openSet.add(hubLink)
    }
    return cells[k]
  }

  // Seed Growing Tree from active cardinal hub portals
  const activeList = []
  for (const dir of activeDoors) {
    const d = CARDINAL_DOORS[dir]
    const cell = addCell(d.portalGx, d.portalGz, DIR_DELTA[dir].opp)
    activeList.push(cell)
  }

  const inOuterBounds = (gx, gz) => {
    if (isHubCell(gx, gz)) return false
    return Math.abs(gx) <= esc.outerRadius && Math.abs(gz) <= esc.outerRadius
  }

  let cellCount = Object.keys(cells).length
  const linkCells = (a, b, dir) => {
    a.openSet.add(dir)
    b.openSet.add(DIR_DELTA[dir].opp)
  }

  while (activeList.length > 0) {
    // 70% newest (long creepy corridors), 30% random (organic branching)
    const idx = rng() < 0.7 ? activeList.length - 1 : Math.floor(rng() * activeList.length)
    const cur = activeList[idx]

    const candidates = []
    if (cellCount < esc.cellBudget) {
      for (const dir of CARDINAL_DIRS) {
        const nd = DIR_DELTA[dir]
        const nx = cur.gx + nd.dx, nz = cur.gz + nd.dz
        if (!inOuterBounds(nx, nz)) continue
        const nk = cellKey(nx, nz)
        if (cells[nk]) continue
        // Anti-staleness: mildly discourage reopening exact cramped prior spots as first choices
        candidates.push({dir, nx, nz, bias: antiSet.has(nk) ? 0.5 : 1.0})
      }
    }

    if (candidates.length === 0) {
      activeList.splice(idx, 1)
      continue
    }

    const pick = candidates[Math.floor(rng() * candidates.length)]
    const next = addCell(pick.nx, pick.nz)
    linkCells(cur, next, pick.dir)
    cellCount++
    activeList.push(next)
  }

  // Controlled braiding loops (prevent trapped dead-end frustration; never pierce hub)
  const cellList = Object.values(cells)
  for (const c of cellList) {
    if (c.openSet.size !== 1) continue
    // Anti-staleness: if this cell wasn't camped, allow braiding into an adjacent outer cell
    const dirs = CARDINAL_DIRS.slice()
    for (let i = dirs.length - 1; i > 0; i--) {
      const j = Math.floor(rng() * (i + 1))
      const tmp = dirs[i]; dirs[i] = dirs[j]; dirs[j] = tmp
    }
    if (rng() > esc.braidChance) continue
    for (const dir of dirs) {
      if (c.openSet.has(dir)) continue
      const nd = DIR_DELTA[dir]
      const nb = cells[cellKey(c.gx + nd.dx, c.gz + nd.dz)]
      if (!nb) continue
      linkCells(c, nb, dir)
      break
    }
  }

  // Ensure openDirs arrays & deterministic elevation steps
  for (const c of cellList) {
    c.openDirs = CARDINAL_DIRS.filter(d => c.openSet.has(d))
    delete c.openSet
    if (esc.elevationRange > 0 && !c.hubLink) {
      const step = Math.round((rng() - 0.5) * 4) / 2 // -1, -0.5, 0, 0.5, 1
      c.elevation = Number((Math.max(0, step) * esc.elevationRange).toFixed(3))
    } else {
      c.elevation = 0
    }
  }

  // Preliminary connectivity BFS to rank furthest cells for Objective Rooms
  const tempLayout = {cells, activeDoors, objectiveKeys: [], spawnPoints: []}
  const bfs0 = verifyMazeConnectivity(tempLayout)
  const ranked = Object.entries(bfs0.distances)
    .sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]))
  const objectiveKeys = []
  for (const [k] of ranked) {
    if (objectiveKeys.length >= esc.objectiveCount) break
    if (cells[k].hubLink) continue
    cells[k].isObjective = true
    objectiveKeys.push(k)
  }
  if (objectiveKeys.length === 0 && ranked.length > 0) {
    const k = ranked[0][0]
    cells[k].isObjective = true
    objectiveKeys.push(k)
  }

  // Assign ambush & entity spawn points (prioritize anti-staleness camped spots + far non-objective dead-ends)
  const spawnPoints = []
  for (const c of cellList) {
    if (c.isAmbushAlcove && !c.hubLink) {
      spawnPoints.push({key: c.key, x: c.wx, z: c.wz, kind: 'ambush'})
    }
  }
  for (const [k, d] of ranked) {
    if (spawnPoints.length >= Math.min(5, 1 + Math.ceil(esc.roundIndex * 0.7))) break
    if (d < 2 || cells[k].isObjective || spawnPoints.some(s => s.key === k)) continue
    spawnPoints.push({key: k, x: cells[k].wx, z: cells[k].wz, kind: 'patrol'})
  }

  // Final tile type classification
  for (const c of cellList) {
    c.tileType = classifyTile(c.openDirs, c.isObjective)
  }

  const layout = {
    runSeed,
    roundIndex: esc.roundIndex,
    seed,
    cellSize: MAZE_CELL_SIZE,
    hubHalfCells: HUB_HALF_CELLS,
    hubHalfWorld: HUB_HALF_WORLD,
    escalation: esc,
    activeDoors,
    sealedDoors: CARDINAL_DIRS.filter(d => !activeDoors.includes(d)),
    cells,
    objectiveKeys,
    spawnPoints,
    mutations,
  }
  layout.connectivity = verifyMazeConnectivity(layout)
  return layout
}

export function createMazeRoundController({runSeed = 101, kidMode = false, onTransition = null} = {}) {
  let seed = Number.isInteger(runSeed) ? runSeed : 101
  let roundIndex = 1
  let hubState = HUB_STATES.INTERMISSION
  let kid = Boolean(kidMode)
  let prevTelemetry = null
  let currentTelemetry = {doorUsage: {}, cellDwellMs: {}}
  let completedObjectives = new Set()
  let lastDoorKey = null
  let layout = generateBasementMaze({runSeed: seed, roundIndex, prevTelemetry: null, kidMode: kid})

  function emit(reason) {
    onTransition?.({reason, hubState, roundIndex, layout, completedObjectives: [...completedObjectives]})
  }

  function startRound() {
    if (hubState === HUB_STATES.ACTIVE_ROUND) return false
    completedObjectives.clear()
    currentTelemetry = {doorUsage: {}, cellDwellMs: {}}
    lastDoorKey = null
    hubState = HUB_STATES.ACTIVE_ROUND
    emit('start_round')
    return true
  }

  function markObjectiveComplete(cellKeyId) {
    if (hubState !== HUB_STATES.ACTIVE_ROUND) return false
    if (!layout.objectiveKeys.includes(cellKeyId)) return false
    completedObjectives.add(cellKeyId)
    if (completedObjectives.size >= layout.objectiveKeys.length) {
      hubState = HUB_STATES.EXTRACTION_RETURN
      emit('extraction_return')
    } else {
      emit('objective_progress')
    }
    return true
  }

  function triggerExtraction() {
    if (hubState === HUB_STATES.INTERMISSION) startRound()
    if (hubState === HUB_STATES.ACTIVE_ROUND) {
      for (const k of layout.objectiveKeys) completedObjectives.add(k)
      hubState = HUB_STATES.EXTRACTION_RETURN
      emit('extraction_return')
    }
    return true
  }

  function finalizeRoundToIntermission() {
    prevTelemetry = {
      doorUsage: {...currentTelemetry.doorUsage},
      cellDwellMs: {...currentTelemetry.cellDwellMs},
    }
    roundIndex += 1
    completedObjectives.clear()
    hubState = HUB_STATES.INTERMISSION
    layout = generateBasementMaze({runSeed: seed, roundIndex, prevTelemetry, kidMode: kid})
    emit('intermission_rebuild')
    return layout
  }

  function checkHubReturn(x, z) {
    if (hubState !== HUB_STATES.EXTRACTION_RETURN) return false
    if (Math.abs(x) <= HUB_INNER_HALF_X && Math.abs(z) <= HUB_INNER_HALF_Z) {
      finalizeRoundToIntermission()
      return true
    }
    return false
  }

  function recordPlayerPos(x, z, dtSec = 0, frozen = false) {
    if (frozen || dtSec <= 0 || hubState === HUB_STATES.INTERMISSION) return
    const {gx, gz} = worldToGrid(x, z)
    if (isHubCell(gx, gz)) {
      lastDoorKey = null
      return
    }
    const k = cellKey(gx, gz)
    const c = layout.cells[k]
    if (!c) return
    currentTelemetry.cellDwellMs[k] = (currentTelemetry.cellDwellMs[k] || 0) + dtSec * 1000
    if (c.hubLink && lastDoorKey !== k) {
      const doorDir = DIR_DELTA[c.hubLink].opp
      currentTelemetry.doorUsage[doorDir] = (currentTelemetry.doorUsage[doorDir] || 0) + 1
      lastDoorKey = k
    }
    if (c.isObjective && hubState === HUB_STATES.ACTIVE_ROUND && !completedObjectives.has(k)) {
      markObjectiveComplete(k)
    }
  }

  function advanceRoundNow() {
    if (hubState === HUB_STATES.ACTIVE_ROUND) triggerExtraction()
    return finalizeRoundToIntermission()
  }

  function setKidMode(on) {
    kid = Boolean(on)
  }

  function resetRun(nextSeed = seed) {
    seed = Number.isInteger(nextSeed) ? nextSeed : seed
    roundIndex = 1
    prevTelemetry = null
    currentTelemetry = {doorUsage: {}, cellDwellMs: {}}
    completedObjectives.clear()
    lastDoorKey = null
    hubState = HUB_STATES.INTERMISSION
    layout = generateBasementMaze({runSeed: seed, roundIndex, prevTelemetry: null, kidMode: kid})
    emit('reset_run')
    return layout
  }

  return {
    getState: () => ({
      runSeed: seed,
      roundIndex,
      hubState,
      kidMode: kid,
      activeDoors: layout.activeDoors.slice(),
      sealedDoors: layout.sealedDoors.slice(),
      outerCellCount: Object.keys(layout.cells).length,
      objectiveKeys: layout.objectiveKeys.slice(),
      completedObjectives: [...completedObjectives],
      mutations: layout.mutations,
      connectivityOk: layout.connectivity.ok,
      layout,
      telemetry: currentTelemetry,
    }),
    getLayout: () => layout,
    getHubState: () => hubState,
    getRoundIndex: () => roundIndex,
    startRound,
    markObjectiveComplete,
    triggerExtraction,
    checkHubReturn,
    recordPlayerPos,
    advanceRoundNow,
    setKidMode,
    resetRun,
  }
}
