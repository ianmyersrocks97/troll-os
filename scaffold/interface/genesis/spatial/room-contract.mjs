// Room Contract v1: stable interface between the Home Room stage/FX/staging lane
// and the parallel 3D God Rooms lane (24 custom per-god rooms).
//
// Invariants (audited 2026-12-25):
// - Floor plan, walk lanes (IN/BESIDE/OUT, HOME, hand/split spots) and camera shell stay fixed in v1.
// - Rooms are static geometry (no per-frame onTick); dynamic FX run through fx-choreo.mjs.
// - Light count is fixed at 1 HemisphereLight + 3 DirectionalLight + 3 PointLight so Three.js
//   never recompiles materials across room swaps or lightning flashes.
// - Keep 1.15w x 1.75h x 1.0d clear above the pedestal; set root.userData.relic = null to
//   let space.mjs stand the god's own 3D item on the pedestal.
// - Triangle budget <= 80,000 (lean <= 78% of full). Procedural geometry only unless desk-art.test.mjs is extended.
import {createTemple, PEDESTAL_TOP} from './temple.mjs'
import {GOD_ROOMS} from './god-rooms/index.mjs'

export const ROOM_CONTRACT_VERSION = 1
export const ROOM_MAX_TRIANGLES = 80_000
export const ROOM_LIGHT_COUNTS = Object.freeze({hemisphere: 1, directional: 3, point: 3})
export const DEFAULT_PEDESTAL = Object.freeze([3.11, PEDESTAL_TOP, 0.43])

export function defaultZones(THREE) {
  return {
    book: new THREE.Box3(new THREE.Vector3(-0.6, 1.17, 0.5), new THREE.Vector3(0.82, 1.69, 1.76)),
    prop: new THREE.Box3(new THREE.Vector3(2.29, 0.3, -0.13), new THREE.Vector3(4.0, 4.15, 1.01)),
    tree: new THREE.Box3(new THREE.Vector3(-0.88, 1.16, -0.88), new THREE.Vector3(2.22, 5.01, 0.82)),
  }
}

export function extractLights(root) {
  const hemisphere = [], directional = [], point = []
  root?.traverse?.(node => {
    if (node.isHemisphereLight) hemisphere.push(node)
    else if (node.isDirectionalLight) directional.push(node)
    else if (node.isPointLight) point.push(node)
  })
  const key = directional[0] ?? null
  const fill = directional[1] ?? null
  // Prefer the lilac rim point light nearest (-3.37, 3.23, 0.12), else the last point light.
  let rim = point.at(-1) ?? null
  let best = Infinity
  for (const p of point) {
    const d = Math.hypot(p.position.x + 3.37, p.position.y - 3.23, p.position.z - 0.12)
    if (d < best) { best = d; rim = p }
  }
  for (const light of [key, fill, rim]) {
    if (light && !Number.isFinite(light.userData?.baseIntensity)) {
      light.userData = {...light.userData, baseIntensity: light.intensity}
    }
  }
  return {
    key,
    fill,
    rim,
    counts: {hemisphere: hemisphere.length, directional: directional.length, point: point.length},
  }
}

export function countRoomTriangles(root) {
  let total = 0
  root?.traverse?.(node => {
    if (!node.isMesh || !node.geometry) return
    const idx = node.geometry.index
    const pos = node.geometry.attributes?.position
    const perMesh = idx ? idx.count / 3 : pos ? pos.count / 3 : 0
    const instances = node.isInstancedMesh ? Math.max(0, Number.isFinite(node.count) ? Math.floor(node.count) : 0) : 1
    total += perMesh * instances
  })
  return total
}

export function normalizeRoom(THREE, raw) {
  if (!raw || !raw.root) throw new Error('Room contract: missing root')
  const fallbackZones = defaultZones(THREE)
  const zones = {
    book: raw.zones?.book?.isBox3 ? raw.zones.book : fallbackZones.book,
    prop: raw.zones?.prop?.isBox3 ? raw.zones.prop : fallbackZones.prop,
    tree: raw.zones?.tree?.isBox3 ? raw.zones.tree : fallbackZones.tree,
  }
  const discovered = extractLights(raw.root)
  const lights = {
    key: raw.lights?.key ?? discovered.key,
    fill: raw.lights?.fill ?? discovered.fill,
    rim: raw.lights?.rim ?? discovered.rim,
  }
  for (const light of Object.values(lights)) {
    if (light && !Number.isFinite(light.userData?.baseIntensity)) {
      light.userData = {...light.userData, baseIntensity: light.intensity}
    }
  }
  let disposed = false
  const innerDispose = typeof raw.dispose === 'function' ? raw.dispose : () => {}
  // Preserve explicit raw version so validateRoom catches mismatches (B3); default only when omitted (e.g. createTemple).
  const version = raw.version === undefined ? ROOM_CONTRACT_VERSION : raw.version
  return {
    ...raw,
    version,
    root: raw.root,
    pedestal: Array.isArray(raw.pedestal) && raw.pedestal.length === 3 ? raw.pedestal : [...DEFAULT_PEDESTAL],
    anchors: raw.anchors,
    zones,
    lights,
    dispose() {
      if (disposed) return
      disposed = true
      innerDispose()
    },
  }
}

export function validateRoom(THREE, room, {maxTriangles = ROOM_MAX_TRIANGLES} = {}) {
  const errors = []
  if (!room || typeof room !== 'object') return {ok: false, errors: ['room is not an object']}
  if (room.version !== ROOM_CONTRACT_VERSION) errors.push(`expected version ${ROOM_CONTRACT_VERSION}, got ${room.version}`)
  if (!room.root?.isObject3D) errors.push('root must be a THREE.Object3D')
  if (!Array.isArray(room.pedestal) || room.pedestal.length !== 3 || !room.pedestal.every(Number.isFinite)) {
    errors.push('pedestal must be a finite [x, y, z] array')
  }
  for (const name of ['tree', 'book', 'prop']) {
    if (!room.anchors?.[name]?.isVector3) errors.push(`anchors.${name} must be a THREE.Vector3`)
    if (!room.zones?.[name]?.isBox3) errors.push(`zones.${name} must be a THREE.Box3`)
  }
  if (typeof room.dispose !== 'function') errors.push('dispose must be a function')
  if (room.root?.isObject3D) {
    const {counts} = extractLights(room.root)
    for (const [k, want] of Object.entries(ROOM_LIGHT_COUNTS)) {
      if (counts[k] !== want) errors.push(`expected ${want} ${k} light(s), got ${counts[k]}`)
    }
    const tris = countRoomTriangles(room.root)
    if (tris > maxTriangles) errors.push(`triangle count ${tris} exceeds budget ${maxTriangles}`)
  }
  return {ok: errors.length === 0, errors}
}

/**
 * Resolve the 3D room for `god`. Checks the custom per-god registry first, validates against
 * Room Contract v1, and falls back to createTemple(THREE, {god, lean}) if absent or invalid.
 */
export function resolveGodRoom(THREE, {god = 'poseidon', lean = false, light = null} = {}, {
  registry = GOD_ROOMS,
  fallback = createTemple,
} = {}) {
  if (registry && Object.hasOwn(registry, god) && typeof registry[god] === 'function') {
    let custom = null
    try {
      const raw = registry[god](THREE, {god, lean, light})
      custom = normalizeRoom(THREE, raw)
      const check = validateRoom(THREE, custom)
      if (check.ok) return custom
      console.warn?.(`Room contract rejected custom room for "${god}": ${check.errors.join('; ')}`)
      custom.dispose()
    } catch (err) {
      console.warn?.(`Room contract error building custom room for "${god}":`, err?.message ?? err)
      custom?.dispose?.()
    }
  }
  return normalizeRoom(THREE, fallback(THREE, {god, lean}))
}
