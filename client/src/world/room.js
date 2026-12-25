// The living space as plain data: blocks, what stands in it, what was pinned. Everything that changes it is one JSON command,
// checked here, so the log, the receipts, undo and the save all speak about the same thing.
import {catalogItem} from '../../../scaffold/interface/genesis/arena/forge/catalog.mjs'
import {GODS} from '../../../scaffold/interface/genesis/arena/roster.mjs'

export const W = 64, H = 20, D = 64, FLOOR = 4
export const BLOCKS = Object.freeze([null,
  {id: 'grass', name: 'Turf', colour: '#5f8f45'}, {id: 'earth', name: 'Earth', colour: '#6a4a35'}, {id: 'stone', name: 'Stone', colour: '#77728a'},
  {id: 'plank', name: 'Plank', colour: '#a06f42'}, {id: 'log', name: 'Log', colour: '#5d3f2a'}, {id: 'brick', name: 'Brick', colour: '#a04f49'},
  {id: 'plaster', name: 'Plaster', colour: '#d8c9ae'}, {id: 'amethyst', name: 'Amethyst', colour: '#7a4fc4'}, {id: 'gold', name: 'Gold', colour: '#d9a441'},
  {id: 'glow', name: 'Lantern', colour: '#ffd98a', glow: 1.6}, {id: 'crystal', name: 'Crystal', colour: '#62e4d8', glow: .7}])
export const WIDGETS = Object.freeze(['dial', 'monitor', 'button'])
export const METERS = Object.freeze(['vram', 'heat', 'load', 'bots', 'vault', 'queue'])
const MOST_FILL = 4096
export const at = (x, y, z) => (y * D + z) * W + x
export const inside = (x, y, z) => x >= 0 && x < W && y >= 0 && y < H && z >= 0 && z < D

/** Turf, a small house without a door leaf, and a fire pit of lanterns: something to start from, all of it his to take apart. */
export function freshBlocks() {
  const b = new Uint8Array(W * H * D), box = (x0, y0, z0, x1, y1, z1, id) => { for (let y = y0; y <= y1; y++) for (let z = z0; z <= z1; z++) for (let x = x0; x <= x1; x++) b[at(x, y, z)] = id }
  box(0, 0, 0, W - 1, 1, D - 1, 3); box(0, 2, 0, W - 1, 2, D - 1, 2); box(0, 3, 0, W - 1, 3, D - 1, 1)
  const F = FLOOR
  box(24, F - 1, 22, 38, F - 1, 33, 4)
  for (const [x0, z0, x1, z1] of [[24, 22, 38, 22], [24, 33, 38, 33], [24, 22, 24, 33], [38, 22, 38, 33]]) { box(x0, F, z0, x1, F, z1, 3); box(x0, F + 1, z0, x1, F + 3, z1, 7) }
  for (const x of [24, 38]) for (const z of [22, 33]) box(x, F, z, x, F + 4, z, 5)
  box(23, F + 4, 21, 39, F + 4, 34, 4); box(25, F + 5, 23, 37, F + 5, 32, 6); box(27, F + 6, 25, 35, F + 6, 30, 6)
  box(30, F, 33, 32, F + 2, 33, 0)
  for (const x of [27, 35]) box(x, F + 1, 33, x + (x < 30 ? 1 : 0), F + 2, 33, 0)
  box(24, F + 1, 26, 24, F + 2, 29, 0); box(38, F + 1, 26, 38, F + 2, 29, 0)
  for (const [x, z] of [[25, 23], [37, 23], [25, 32], [37, 32]]) b[at(x, F + 3, z)] = 10
  for (const [x, z] of [[29, 36], [33, 36]]) { box(x, F, z, x, F + 1, z, 5); b[at(x, F + 2, z)] = 10 }
  return b
}
export function pack(blocks) {                                   // runs of [count, id]: a room is mostly the same few
  const out = []
  for (let i = 0; i < blocks.length;) { let n = 1; while (i + n < blocks.length && blocks[i + n] === blocks[i]) n++; out.push(n, blocks[i]); i += n }
  return out
}
export function unpack(runs) {
  const b = new Uint8Array(W * H * D)
  let i = 0
  if (!Array.isArray(runs) || runs.length % 2) return null
  for (let k = 0; k < runs.length; k += 2) {
    const [n, id] = [runs[k], runs[k + 1]]
    if (!Number.isInteger(n) || n < 1 || i + n > b.length || !Number.isInteger(id) || id < 0 || id >= BLOCKS.length) return null
    b.fill(id, i, i += n)
  }
  return i === b.length ? b : null
}

const int = (lo, hi) => v => Number.isInteger(v) && v >= lo && v <= hi, one = list => v => list.includes(v), num = (lo, hi) => v => typeof v === 'number' && v >= lo && v <= hi
const X = int(0, W - 1), Y = int(1, H - 1), Z = int(0, D - 1), ID = v => typeof v === 'string' && /^[\w.:-]{1,64}$/.test(v)
const BLOCK = v => v === null || BLOCKS.some(b => b?.id === v), text = n => v => typeof v === 'string' && v.length <= n && !/[\p{Cc}]/u.test(v)
const spot = {x: num(0, W), z: num(0, D)}, thing = {id: ID, item: v => !!catalogItem(v), seed: int(0, 2 ** 32 - 1), detail: one(['draft', 'fine', 'museum']), ...spot, y: num(0, H), yaw: num(-7, 7)}
const pin = {id: ID, widget: one(WIDGETS), source: v => METERS.includes(v) || ID(v), title: text(60), body: text(400), ...spot, y: num(0, H), yaw: num(-7, 7)}
/** name: [what it needs, what it may take]. */
export const COMMANDS = Object.freeze({
  'block.set': [{x: X, y: Y, z: Z, block: BLOCK}, {}],
  'block.fill': [{x0: X, y0: Y, z0: Z, x1: X, y1: Y, z1: Z, block: BLOCK}, {}],
  'blocks.lay': [{cells: v => Array.isArray(v) && v.length <= MOST_FILL && v.every(c => Array.isArray(c) && c.length === 4 && X(c[0]) && Y(c[1]) && Z(c[2]) && int(0, BLOCKS.length - 1)(c[3]))}, {}],
  'thing.put': [thing, {}], 'thing.remove': [{id: ID}, {}],
  'pin.put': [pin, {}], 'pin.remove': [{id: ID}, {}],
  'temple.open': [{god: one(GODS), ...spot}, {}], 'temple.close': [{god: one(GODS)}, {}],
  'trophy.add': [{id: ID, name: text(60), when: int(0, 1e14)}, {}], 'trophy.remove': [{id: ID}, {}],
})
export function check(command) {
  if (!command || typeof command !== 'object' || Array.isArray(command)) throw Error('A command is an object, like {"cmd":"block.set","x":30,"y":4,"z":30,"block":"gold"}')
  const {cmd, ...args} = command
  if (typeof cmd !== 'string' || !Object.hasOwn(COMMANDS, cmd)) throw Error('There is no command ' + String(cmd).slice(0, 40) + '. There are: ' + Object.keys(COMMANDS).join(', '))
  const [need, may] = COMMANDS[cmd], all = {...need, ...may}
  for (const k of Object.keys(args)) if (!Object.hasOwn(all, k)) throw Error(`${cmd} takes no ${k}`)
  for (const k in need) if (!Object.hasOwn(args, k)) throw Error(`${cmd} needs ${k}`)
  for (const [k, v] of Object.entries(args)) if (!all[k](v)) throw Error(`${cmd}: ${k} is not allowed`)
  return {cmd, ...args}
}
const LISTS = {thing: 'things', pin: 'pins', temple: 'temples', trophy: 'trophies'}, MOST = {things: 80, pins: 40, temples: 24, trophies: 200}

export function createRoom(saved = null, onChange = () => {}) {
  let blocks, lists, player, rev = 0
  const fresh = () => { blocks = freshBlocks(); lists = {things: [], pins: [], temples: [], trophies: []}; player = null }
  /** False when the file is not a room; then a fresh one is there. Single bad entries are left out. */
  function load(state) {
    fresh()
    if (!state) return true
    const b = state.version === 1 && unpack(state.blocks)
    rev = Number.isInteger(state?.rev) && state.rev >= 0 ? state.rev : 0
    if (!b) return false
    blocks = b
    for (const [kind, name] of Object.entries(LISTS)) for (const e of Array.isArray(state[name]) ? state[name].slice(0, MOST[name]) : []) {
      try { const {cmd, ...ok} = check({...e, cmd: kind + (kind === 'temple' ? '.open' : kind === 'trophy' ? '.add' : '.put')}); lists[name].push(ok) } catch { /* left out */ }
    }
    const p = state.player
    if (p && [p.x, p.y, p.z, p.yaw].every(Number.isFinite) && inside(Math.floor(p.x), Math.floor(p.y), Math.floor(p.z))) player = {x: p.x, y: p.y, z: p.z, yaw: p.yaw}
    return true
  }
  /** Does it and returns {command, undo, diff}: undo is a command too, diff is lines of -/+. */
  function run(raw) {
    const c = check(raw), [kind, verb] = c.cmd.split('.'), diff = []
    let undo
    if (kind === 'block' || kind === 'blocks') {
      const cells = []
      if (verb === 'set') cells.push([c.x, c.y, c.z, idOf(c.block)])
      else if (verb === 'lay') cells.push(...c.cells)
      else {
        const [x0, x1] = [c.x0, c.x1].sort((a, b) => a - b), [y0, y1] = [c.y0, c.y1].sort((a, b) => a - b), [z0, z1] = [c.z0, c.z1].sort((a, b) => a - b)
        if ((x1 - x0 + 1) * (y1 - y0 + 1) * (z1 - z0 + 1) > MOST_FILL) throw Error(`block.fill: at most ${MOST_FILL} blocks at once`)
        for (let y = y0; y <= y1; y++) for (let z = z0; z <= z1; z++) for (let x = x0; x <= x1; x++) cells.push([x, y, z, idOf(c.block)])
      }
      const was = []
      for (const [x, y, z, id] of cells) { const i = at(x, y, z); if (blocks[i] !== id) { was.push([x, y, z, blocks[i]]); if (diff.length < 24) diff.push(`- blocks[${x},${y},${z}] ${BLOCKS[blocks[i]]?.id ?? 'air'}`, `+ blocks[${x},${y},${z}] ${BLOCKS[id]?.id ?? 'air'}`); blocks[i] = id } }
      if (was.length > 12) diff.push(`  ... ${was.length} blocks in all`)
      undo = was.length ? {cmd: 'blocks.lay', cells: was.reverse()} : null
    } else {
      const name = LISTS[kind], list = lists[name], {cmd, ...entry} = c, key = kind === 'temple' ? 'god' : 'id', i = list.findIndex(e => e[key] === entry[key])
      const verbs = kind === 'temple' ? ['open', 'close'] : kind === 'trophy' ? ['add', 'remove'] : ['put', 'remove']
      if (verb === verbs[0]) {
        if (i < 0 && list.length >= MOST[name]) throw Error(`No room for more ${name}: ${MOST[name]} is the most`)
        undo = i < 0 ? {cmd: `${kind}.${verbs[1]}`, [key]: entry[key]} : {...list[i], cmd}
        if (i >= 0) { diff.push(`- ${name}[${entry[key]}] ${JSON.stringify(list[i])}`); list[i] = entry } else list.push(entry)
        diff.push(`+ ${name}[${entry[key]}] ${JSON.stringify(entry)}`)
      } else {
        if (i < 0) throw Error(`There is no ${kind} ${entry[key]}`)
        undo = {...list[i], cmd: `${kind}.${verbs[0]}`}
        diff.push(`- ${name}[${entry[key]}] ${JSON.stringify(list[i])}`)
        list.splice(i, 1)
      }
    }
    const done = {command: c, undo, diff}
    onChange(done)
    return done
  }
  const idOf = name => name === null ? 0 : BLOCKS.findIndex(b => b?.id === name)
  const room = {
    load, run, get blocks() { return blocks }, get lists() { return lists },
    get rev() { return rev }, set rev(v) { rev = v }, get player() { return player }, set player(v) { player = v },
    solid: (x, y, z) => y < 0 || inside(x, y, z) && blocks[at(x, y, z)] > 0,
    /** Height of the first free cell from the top down: where something can stand. */
    top(x, z, from = H - 1) { x = clampInt(x, W); z = clampInt(z, D); for (let y = Math.min(H - 1, Math.floor(from)); y >= 0; y--) if (blocks[at(x, y, z)]) return y + 1; return 0 },
    state: () => ({version: 1, rev, size: [W, H, D], blocks: pack(blocks), ...structuredClone(lists), player}),
  }
  room.damaged = !load(saved)
  return room
}
const clampInt = (v, n) => Math.max(0, Math.min(n - 1, Math.floor(v)))

/** The first block a look hits, and the free cell in front of it (Amanatides and Woo). */
export function look(room, o, d, far = 7) {
  let x = Math.floor(o.x), y = Math.floor(o.y), z = Math.floor(o.z), face = [0, 0, 0], t = 0
  const step = [Math.sign(d.x), Math.sign(d.y), Math.sign(d.z)], inv = [d.x, d.y, d.z].map(v => v ? Math.abs(1 / v) : Infinity)
  const next = [d.x, d.y, d.z].map((v, i) => { const p = [o.x, o.y, o.z][i], c = Math.floor(p); return v > 0 ? (c + 1 - p) * inv[i] : v < 0 ? (p - c) * inv[i] : Infinity })
  while (t <= far) {
    if (inside(x, y, z) && room.solid(x, y, z)) return {x, y, z, before: {x: x + face[0], y: y + face[1], z: z + face[2]}, t}
    const i = next[0] < next[1] ? next[0] < next[2] ? 0 : 2 : next[1] < next[2] ? 1 : 2
    t = next[i]; next[i] += inv[i]; face = [0, 0, 0]; face[i] = -step[i]
    if (i === 0) x += step[0]; else if (i === 1) y += step[1]; else z += step[2]
  }
  return null
}

/** A box walking among blocks. Moves one axis at a time, so it slides along walls; outside the 64x64 voxel base, follows worldGround across City & Meadow. */
export function walk(room, p, v, dt, {half = .3, tall = 1.75, worldGround = null, worldBounds = null} = {}) {
  const minX = worldBounds ? worldBounds.minX + half : half
  const maxX = worldBounds ? worldBounds.maxX - half : W - half
  const minZ = worldBounds ? worldBounds.minZ + half : half
  const maxZ = worldBounds ? worldBounds.maxZ - half : D - half
  const inVoxel = (x, z) => x >= 0 && x < W && z >= 0 && z < D
  const hits = (x, y, z) => {
    for (let i = Math.floor(x - half); i <= Math.floor(x + half); i++) {
      for (let k = Math.floor(z - half); k <= Math.floor(z + half); k++) {
        if (!inVoxel(i, k)) continue
        for (let j = Math.floor(y); j <= Math.floor(y + tall); j++) if (room.solid(i, j, k)) return true
      }
    }
    return false
  }
  // Never further than a third of a block between two checks, or a fast fall would go through the floor.
  const n = Math.max(1, Math.ceil(Math.max(Math.abs(v.x), Math.abs(v.y), Math.abs(v.z)) * dt / .3)), h = dt / n
  let ground = false
  for (let i = 0; i < n; i++) {
    const x = Math.max(minX, Math.min(maxX, p.x + v.x * h)), z = Math.max(minZ, Math.min(maxZ, p.z + v.z * h)), y = p.y + v.y * h
    if (!hits(x, p.y, p.z)) p.x = x
    if (!hits(p.x, p.y, z)) p.z = z
    if (worldGround && !inVoxel(p.x, p.z)) {
      const gy = worldGround(p.x, p.z)
      if (y <= gy) { p.y = gy; v.y = 0; ground = true }
      else p.y = y
    } else if (!hits(p.x, y, p.z)) {
      p.y = y
    } else {
      if (v.y < 0) { p.y = Math.floor(y) + 1; ground = true; if (hits(p.x, p.y, p.z)) p.y += 1 }
      v.y = 0
    }
  }
  return ground
}
