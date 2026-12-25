// What a job lays, block by block, from the bottom up. Block numbers are those of room.js.
import {FLOOR, W, D} from './room.js'
import {GODS} from '../../../scaffold/interface/genesis/arena/roster.mjs'
export const CRATES = Object.freeze({x: 44.5, z: 38.5}), DESK = Object.freeze({x: 50.5, z: 34.5})          // the wood store, and where HIVE's own tasks are worked at

/** Every god has one place on the way round the edge, always the same. facing: the direction out of the portal. */
export function templeSite(god) {
  const i = GODS.indexOf(god), side = Math.floor(i / 6), k = 11 + i % 6 * 8, near = 5
  const [x, z] = [[k, near], [W - near, k], [W - k, D - near], [near, D - k]][side]
  return {x: Math.round(x), z: Math.round(z), facing: [[0, 1], [-1, 0], [0, -1], [1, 0]][side]}
}
export function templeCells(god) {
  const {x, z} = templeSite(god), out = [], put = (dx, y, dz, id) => out.push([x + dx, y, z + dz, id]), F = FLOOR, gem = GODS.indexOf(god) % 3 ? 8 : 11
  for (let a = -3; a <= 3; a++) for (let b = -3; b <= 3; b++) put(a, F - 1, b, Math.max(Math.abs(a), Math.abs(b)) === 3 ? 9 : 3)
  for (let y = F; y < F + 4; y++) for (const a of [-3, 3]) for (const b of [-3, 3]) put(a, y, b, 7)
  for (let a = -3; a <= 3; a++) for (let b = -3; b <= 3; b++) put(a, F + 4, b, Math.max(Math.abs(a), Math.abs(b)) === 3 ? 9 : 7)
  for (let a = -2; a <= 2; a++) for (let b = -2; b <= 2; b++) put(a, F + 5, b, 6)
  put(0, F + 6, 0, gem)
  return out
}
// Wings of the house: [x0, z0, x1, z1, the opening in the wall between]
const WINGS = [[38, 24, 47, 32, [38, 27, 38, 29]], [15, 24, 24, 32, [24, 27, 24, 29]], [26, 13, 36, 22, [30, 22, 32, 22]]]
export function wingCells(n) {
  const w = WINGS[n]
  if (!w) return null
  const [x0, z0, x1, z1, [a0, b0, a1, b1]] = w, F = FLOOR, out = [], edge = (x, z) => x === x0 || x === x1 || z === z0 || z === z1
  for (let x = x0; x <= x1; x++) for (let z = z0; z <= z1; z++) out.push([x, F - 1, z, 4])
  for (let y = F; y < F + 4; y++) for (let x = x0; x <= x1; x++) for (let z = z0; z <= z1; z++) {
    const corner = (x === x0 || x === x1) && (z === z0 || z === z1), open = x >= a0 && x <= a1 && z >= b0 && z <= b1 && y < F + 3
    const window = y > F && y < F + 3 && !corner && edge(x, z) && ((x === x0 || x === x1 ? z - z0 : x - x0) % 4) === 2
    out.push([x, y, z, open || window || !edge(x, z) ? 0 : corner ? 5 : y === F ? 3 : 7])
  }
  for (let x = x0; x <= x1; x++) for (let z = z0; z <= z1; z++) out.push([x, F + 4, z, 4])
  out.push([x0 + 1, F + 3, z0 + 1, 10], [x1 - 1, F + 3, z1 - 1, 10])
  return out
}
/** Every order: what the workshop really makes for it, and what is laid while it does. */
export function planOf(order, built) {
  if (order.cmd === 'order.temple') { const s = templeSite(order.god); return {item: 'arch', god: order.god, title: 'Temple portal', site: {x: s.x + .5, z: s.z + .5}, cells: templeCells(order.god), yaw: Math.atan2(...s.facing)} }
  if (order.cmd === 'order.room') { const n = [0, 1, 2].find(n => !built.has(n)); if (n === undefined) return null; const [x0, z0, x1, z1] = WINGS[n]; return {item: 'lamp', god: 'golem', title: ['East', 'West', 'North'][n] + ' wing', site: {x: (x0 + x1 + 1) / 2, z: (z0 + z1 + 1) / 2}, cells: wingCells(n), wing: n, yaw: 0} }
  return {item: order.item, god: 'golem', cells: null, yaw: 0}
}
