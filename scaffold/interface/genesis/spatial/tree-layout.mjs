// Deterministic World Tree layout from slot id, region, catalog order and parent links.
export const RING_CAP = 6
export const MIN_DISTANCE = 0.28
export const BOUNDS = Object.freeze({minX: -8, maxX: 8, minY: -8, maxY: 8})
export const REGIONS = Object.freeze(['above', 'center', 'below', 'edge'])
export const ROOT_ID = 'world'
export const INPUT_GATE = 2
export const HOME_ID = 'slot:place:P01'
export const MEMORY_ID = 'slot:place:P05'

const REGION_ANGLE = Object.freeze({above: 90, center: 180, below: 270, edge: 0})
const REGION_R = 2.0, PLACE_R = 4.2, CHILD_Z0_GAP = 0.72, CHILD_Z0_STEP = 0.40
const RING1_R = 1.05, RING2_R = 1.85, PLACE_FAN_STEP = 16, Z1_MAX_R = 7.5, Z0_GRID = 0.32, Z0_GRID_MIN = -7.68
const ID_RE = /^(?:world|above|center|below|edge|slot:(?:place|domain|position):[PDS][0-9]{2})$/
const LINK_KINDS = Object.freeze(['world_contains_region', 'region_contains_place', 'place_has_position', 'place_has_domain'])
const ZOOMS = Object.freeze(['Z0', 'Z1', 'Z2', 'Z3'])

const fail = reason => ({ok: false, reason})
const isObj = value => value !== null && typeof value === 'object' && !Array.isArray(value)
const round6 = n => Math.round(n * 1e6) / 1e6
const polar = (cx, cy, radius, deg) => {
  const rad = deg * Math.PI / 180
  return {x: round6(cx + radius * Math.cos(rad)), y: round6(cy + radius * Math.sin(rad))}
}
const dist = (a, b) => Math.hypot(a.x - b.x, a.y - b.y)
const slotKind = id => id.startsWith('slot:place:') ? 'place'
  : id.startsWith('slot:domain:') ? 'domain' : id.startsWith('slot:position:') ? 'position' : null
const fanAngle = (base, index, count, step) => count <= 1 ? base : base + (index - (count - 1) / 2) * step
const ringSlots = children => {
  const rings = []
  for (let i = 0; i < children.length; i += RING_CAP) rings.push(children.slice(i, i + RING_CAP))
  return rings
}
function readOrder(row, fallback) {
  if (!Object.hasOwn(row, 'order')) return fallback
  return Number.isInteger(row.order) && row.order >= 0 ? row.order : null
}
function takeId(row) {
  if (!isObj(row)) return null
  const id = row.slot_id ?? row.id
  return typeof id === 'string' && ID_RE.test(id) ? id : null
}
function addNode(bag, node) {
  if (bag.ids.has(node.id)) return fail('duplicate_slot')
  bag.ids.add(node.id); bag.nodes.push(node); return null
}

function parseCatalog(world) {
  if (!isObj(world) || !isObj(world.regions)) return fail('invalid_world')
  const bag = {ids: new Set(), nodes: []}
  for (const key of Object.keys(world.regions)) if (!REGIONS.includes(key)) return fail('unknown_region')
  for (let r = 0; r < REGIONS.length; r++) {
    const region = REGIONS[r], block = world.regions[region]
    if (!isObj(block) || block.region !== region || !Array.isArray(block.places)) return fail('invalid_world')
    const errRegion = addNode(bag, {id: region, kind: 'region', parent: ROOT_ID, region, order: r})
    if (errRegion) return errRegion
    for (let p = 0; p < block.places.length; p++) {
      const place = block.places[p], id = takeId(place)
      if (!id || slotKind(id) !== 'place') return fail('invalid_world')
      if (place.region !== region) return fail(REGIONS.includes(place.region) ? 'invalid_world' : 'unknown_region')
      const order = readOrder(place, p)
      if (order === null) return fail('missing_order')
      const errPlace = addNode(bag, {id, kind: 'place', parent: region, region, order})
      if (errPlace) return errPlace
      if (!Array.isArray(place.positions) || !Array.isArray(place.domains)) return fail('invalid_world')
      for (let i = 0; i < place.positions.length; i++) {
        const sid = takeId(place.positions[i])
        if (!sid || slotKind(sid) !== 'position') return fail('invalid_world')
        const sOrder = readOrder(place.positions[i], i)
        if (sOrder === null) return fail('missing_order')
        const errSeat = addNode(bag, {id: sid, kind: 'position', parent: id, region, order: sOrder})
        if (errSeat) return errSeat
      }
      for (let i = 0; i < place.domains.length; i++) {
        const did = takeId(place.domains[i])
        if (!did || slotKind(did) !== 'domain') return fail('invalid_world')
        const dOrder = readOrder(place.domains[i], place.positions.length + i)
        if (dOrder === null) return fail('missing_order')
        const errDomain = addNode(bag, {id: did, kind: 'domain', parent: id, region, order: dOrder})
        if (errDomain) return errDomain
      }
    }
  }
  return finishParse(bag)
}

function parseProjection(world) {
  if (!Array.isArray(world.places) || !Array.isArray(world.domains)) return fail('invalid_world')
  const positions = Array.isArray(world.positions) ? world.positions : []
  const bag = {ids: new Set(), nodes: []}
  for (const region of Array.isArray(world.regions) ? world.regions : REGIONS) {
    if (!REGIONS.includes(region)) return fail('unknown_region')
  }
  for (let r = 0; r < REGIONS.length; r++) {
    const errRegion = addNode(bag, {id: REGIONS[r], kind: 'region', parent: ROOT_ID, region: REGIONS[r], order: r})
    if (errRegion) return errRegion
  }
  const placeOrder = new Map()
  for (let i = 0; i < world.places.length; i++) {
    const place = world.places[i], id = takeId(place)
    if (!id || slotKind(id) !== 'place') return fail('invalid_world')
    if (!REGIONS.includes(place.region)) return fail('unknown_region')
    const order = readOrder(place, placeOrder.get(place.region) ?? 0)
    if (order === null) return fail('missing_order')
    placeOrder.set(place.region, (placeOrder.get(place.region) ?? 0) + 1)
    const errPlace = addNode(bag, {id, kind: 'place', parent: place.region, region: place.region, order})
    if (errPlace) return errPlace
  }
  const childCount = new Map()
  for (const [rows, kind] of [[positions, 'position'], [world.domains, 'domain']]) {
    for (const row of rows) {
      const id = takeId(row)
      if (!id || slotKind(id) !== kind) return fail('invalid_world')
      if (typeof row.parent !== 'string') return fail('invalid_world')
      if (kind === 'position' ? (!REGIONS.includes(row.region) && row.region != null)
        : (row.region != null && !REGIONS.includes(row.region))) return fail('unknown_region')
      const n = childCount.get(row.parent) ?? 0, order = readOrder(row, n)
      if (order === null) return fail('missing_order')
      childCount.set(row.parent, n + 1)
      const err = addNode(bag, {id, kind, parent: row.parent, region: row.region ?? null, order})
      if (err) return err
    }
  }
  return finishParse(bag)
}

function parseSlots(slots) {
  if (!Array.isArray(slots) || slots.length === 0) return fail('invalid_world')
  const bag = {ids: new Set(), nodes: []}
  for (const row of slots) {
    if (!isObj(row) || typeof row.id !== 'string' || !ID_RE.test(row.id)) return fail('invalid_world')
    if (!Object.hasOwn(row, 'order') || !Number.isInteger(row.order) || row.order < 0) return fail('missing_order')
    const kind = row.kind ?? (row.id === ROOT_ID ? 'root' : REGIONS.includes(row.id) ? 'region' : slotKind(row.id))
    if (!kind) return fail('invalid_world')
    if (kind !== 'root' && kind !== 'region' && !REGIONS.includes(row.region)) return fail('unknown_region')
    const parent = row.parent ?? (kind === 'region' ? ROOT_ID : null)
    if (kind !== 'root' && typeof parent !== 'string') return fail('invalid_world')
    const err = addNode(bag, {id: row.id, kind, parent, region: row.region ?? (kind === 'region' ? row.id : null),
      order: row.order})
    if (err) return err
  }
  if (!bag.ids.has(ROOT_ID)) {
    const err = addNode(bag, {id: ROOT_ID, kind: 'root', parent: null, region: null, order: 0})
    if (err) return err
  }
  for (const region of REGIONS) {
    if (!bag.ids.has(region)) {
      const err = addNode(bag, {id: region, kind: 'region', parent: ROOT_ID, region, order: REGIONS.indexOf(region)})
      if (err) return err
    }
  }
  return finishParse(bag)
}

function finishParse(bag) {
  if (!bag.ids.has(ROOT_ID)) bag.nodes.unshift({id: ROOT_ID, kind: 'root', parent: null, region: null, order: 0})
  const byId = new Map(bag.nodes.map(node => [node.id, node]))
  for (const node of bag.nodes) {
    if (node.kind === 'root') continue
    if (!byId.has(node.parent)) return fail('invalid_world')
    const seen = new Set()
    let walk = node
    while (walk) {
      if (seen.has(walk.id)) return fail('cyclic_parent')
      seen.add(walk.id)
      walk = walk.parent == null ? null : byId.get(walk.parent)
    }
    if (node.kind === 'place' && node.parent !== node.region) return fail('invalid_world')
    if (node.kind === 'domain' || node.kind === 'position') {
      const parent = byId.get(node.parent)
      if (!parent || parent.kind !== 'place') return fail('invalid_world')
      if (node.region && node.region !== parent.region) return fail('unknown_region')
      node.region = parent.region
    }
  }
  const orders = new Map()
  for (const node of bag.nodes) {
    if (node.parent == null) continue
    if (!orders.has(node.parent)) orders.set(node.parent, new Set())
    if (orders.get(node.parent).has(node.order)) return fail('duplicate_order')
    orders.get(node.parent).add(node.order)
  }
  return {ok: true, nodes: bag.nodes}
}

export function parseWorldMap(input) {
  try {
    if (!isObj(input)) return fail('invalid_world')
    if (Array.isArray(input.slots)) return parseSlots(input.slots)
    if (isObj(input.world) && isObj(input.world.regions) && !Array.isArray(input.world.regions)) {
      return parseCatalog(input.world)
    }
    if (isObj(input.regions) && !Array.isArray(input.regions)) return parseCatalog(input)
    if (Array.isArray(input.places) && Array.isArray(input.domains)) return parseProjection(input)
    return fail('invalid_world')
  } catch { return fail('invalid_world') }
}


const childrenOf = (nodes, parent) =>
  nodes.filter(node => node.parent === parent).sort((a, b) => a.order - b.order || (a.id < b.id ? -1 : 1))
const z0StackFits = count => count <= 0 || PLACE_R + CHILD_Z0_GAP + (count - 1) * CHILD_Z0_STEP <= BOUNDS.maxX

function ringRadii(ringCount) {
  const natural = []
  for (let r = 0; r < ringCount; r++) natural.push(r === 0 ? RING1_R : RING2_R + (r - 1) * 0.8)
  if (ringCount === 0 || natural[ringCount - 1] <= Z1_MAX_R) return {radii: natural, shrink: false}
  if (ringCount === 1) return {radii: [RING1_R], shrink: false}
  return {radii: natural.map((_, r) => RING1_R + r * (Z1_MAX_R - RING1_R) / (ringCount - 1)), shrink: true}
}

function firstFreeZ0(occupied) {
  for (let iy = 0; iy <= 48; iy++) {
    const y = round6(Z0_GRID_MIN + iy * Z0_GRID)
    for (let ix = 0; ix <= 48; ix++) {
      const point = {x: round6(Z0_GRID_MIN + ix * Z0_GRID), y}
      if (inside(point) && occupied.every(other => dist(other, point) >= MIN_DISTANCE)) return point
    }
  }
  return null
}

function placeZ0(nodes) {
  const pos = new Map([[ROOT_ID, {x: 0, y: 0}]])
  const overflowKids = []
  for (const region of REGIONS) {
    if (!nodes.find(node => node.id === region)) continue
    pos.set(region, polar(0, 0, REGION_R, REGION_ANGLE[region]))
    const places = childrenOf(nodes, region)
    for (let i = 0; i < places.length; i++) {
      const place = places[i]
      const at = polar(0, 0, PLACE_R, fanAngle(REGION_ANGLE[region], i, places.length, PLACE_FAN_STEP))
      pos.set(place.id, at)
      const kids = childrenOf(nodes, place.id)
      if (z0StackFits(kids.length)) {
        const bearing = Math.atan2(at.y, at.x) * 180 / Math.PI
        for (let k = 0; k < kids.length; k++) {
          pos.set(kids[k].id, polar(0, 0, PLACE_R + CHILD_Z0_GAP + k * CHILD_Z0_STEP, bearing))
        }
      } else overflowKids.push(...kids)
    }
  }
  if (overflowKids.length) {
    const occupied = [...pos.values()]
    for (const kid of overflowKids) {
      const point = firstFreeZ0(occupied)
      if (!point) return pos
      pos.set(kid.id, point); occupied.push(point)
    }
  }
  return pos
}

function placeZ1(nodes, z0) {
  const pos = new Map(nodes.map(node => [node.id, z0.get(node.id)]))
  for (const place of nodes.filter(node => node.kind === 'place')) {
    pos.set(place.id, {x: 0, y: 0})
    const rings = ringSlots(childrenOf(nodes, place.id))
    const {radii, shrink} = ringRadii(rings.length)
    for (let r = 0; r < rings.length; r++) {
      const ring = rings[r], step = ring.length <= 1 ? 0 : 360 / ring.length
      const rot = shrink && r % 2 ? step / 2 : 0
      for (let i = 0; i < ring.length; i++) pos.set(ring[i].id, polar(0, 0, radii[r], -90 + rot + i * step))
    }
  }
  return pos
}

function inside(point) {
  return Number.isFinite(point.x) && Number.isFinite(point.y) &&
    point.x >= BOUNDS.minX && point.x <= BOUNDS.maxX && point.y >= BOUNDS.minY && point.y <= BOUNDS.maxY
}
const linkKind = (parent, child) => parent.kind === 'root' ? 'world_contains_region'
  : parent.kind === 'region' ? 'region_contains_place'
  : child.kind === 'position' ? 'place_has_position' : 'place_has_domain'

export function layoutWorld(input) {
  const parsed = parseWorldMap(input)
  if (!parsed.ok) return parsed
  const nodes = parsed.nodes, z0 = placeZ0(nodes), z1 = placeZ1(nodes, z0)
  const byId = new Map(nodes.map(node => [node.id, node]))
  const laid = nodes.map(node => {
    const a = z0.get(node.id), b = z1.get(node.id)
    if (!a || !b || !inside(a) || !inside(b)) return null
    const kids = childrenOf(nodes, node.id)
    return {id: node.id, kind: node.kind, parent: node.parent, region: node.region, order: node.order,
      z0: a, z1: b, rings: node.kind === 'place' ? ringSlots(kids).map(ring => ring.map(child => child.id)) : []}
  })
  if (laid.some(node => node === null)) return fail('out_of_bounds')
  laid.sort((a, b) => a.id < b.id ? -1 : a.id > b.id ? 1 : 0)
  const links = nodes.filter(node => node.parent != null).map(node => ({
    parent: node.parent, child: node.id, kind: linkKind(byId.get(node.parent), node),
  })).sort((a, b) => a.parent < b.parent ? -1 : a.parent > b.parent ? 1 : a.child < b.child ? -1 : a.child > b.child ? 1 : 0)
  const overflow = laid.filter(node => node.kind === 'place' && childrenOf(nodes, node.id).length > RING_CAP)
    .map(node => ({parent: node.id, cap: RING_CAP, childCount: childrenOf(nodes, node.id).length, rings: node.rings}))
  return {ok: true, layout: {version: 1, ringCap: RING_CAP, minDistance: MIN_DISTANCE,
    bounds: {minX: BOUNDS.minX, maxX: BOUNDS.maxX, minY: BOUNDS.minY, maxY: BOUNDS.maxY},
    overflowRule: 'second_ring', nodes: laid, links, overflow}}
}

function writeValue(value) {
  if (value === null) return 'null'
  if (typeof value === 'number') return round6(value).toFixed(6)
  if (typeof value === 'string') return JSON.stringify(value)
  if (typeof value === 'boolean') return value ? 'true' : 'false'
  if (Array.isArray(value)) return '[' + value.map(writeValue).join(',') + ']'
  return '{' + Object.keys(value).sort().map(key => JSON.stringify(key) + ':' + writeValue(value[key])).join(',') + '}'
}
export function serialiseLayout(layout) { return writeValue(layout) }
export function destinationsOf(layout) {
  return layout.nodes.filter(node => node.kind === 'place' || node.kind === 'domain').map(node => node.id)
}

function focusPlace(layout, focusId) {
  const node = layout.nodes.find(item => item.id === focusId)
  if (!node) return null
  if (node.kind === 'place') return node.id
  if (node.kind === 'domain' || node.kind === 'position') return node.parent
  return null
}
function knownFocus(layout, focusId) {
  if (focusId == null) return true
  if (typeof focusId !== 'string') return false
  return focusId === ROOT_ID || focusId === 'Z0' || focusId === 'Z2' || REGIONS.includes(focusId) ||
    layout.nodes.some(node => node.id === focusId)
}

export function shownNodes(layout, focusId) {
  if (!layout || !Array.isArray(layout.nodes) || !knownFocus(layout, focusId)) return fail('unknown_focus')
  const z0 = layout.nodes.filter(node => node.kind === 'root' || node.kind === 'region' || node.kind === 'place')
    .map(node => node.id)
  let z1 = []
  const placeId = focusPlace(layout, focusId)
  if (placeId) z1 = [placeId, ...layout.nodes.find(node => node.id === placeId).rings.flat()]
  else if (REGIONS.includes(focusId)) z1 = [focusId, ...layout.nodes.filter(node => node.parent === focusId).map(node => node.id)]
  const atOverview = focusId === ROOT_ID || focusId === 'Z0' || focusId === 'Z2' || focusId == null
  const shown = atOverview ? z0 : z1
  const visible = new Set(shown)
  return {ok: true, z0, z1, shown, dissolve: layout.nodes.map(node => node.id).filter(id => !visible.has(id))}
}

const startStates = layout => ['Z2', 'Z0', ...REGIONS.map(region => 'Z1:' + region), ...destinationsOf(layout)]

// Emitter cites. Each names the committed file and line where a DOM listener, key map or
// visible control turns one user action into the event. The test reads every cited line
// and checks that its token is really there.
const ROOM = (line, token) => ({file: 'spatial/room.mjs', line, token})
const INPUT = (line, token) => ({file: 'spatial/input.mjs', line, token})
const MAIN = (line, token) => ({file: 'main.mjs', line, token})

const nodeOf = (layout, id) => layout.nodes.find(node => node.id === id)
const focusOf = s => s.zone === 'Z0' ? 'Z0' : s.zone === 'Z2' ? 'Z2' : s.zone === 'Z1' ? s.region : s.selection
const open = s => !s.stopped && !s.dialog
const dialog = (layout, s) => s.dialog
const inZone = (zone, extra = () => true) => (layout, s) => open(s) && s.zone === zone && extra(layout, s)
const selKind = (layout, s) => nodeOf(layout, s.selection)?.kind
const row = (id, action, event, args, when, emit, gated = false) => ({id, action, event, args, when, emit, gated})

// Argument sources. A destination argument is "gated": a map or list tap counts only when
// shownNodes(layout, focus) shows that destination in the current zoom state.
const ARGS = Object.freeze({
  none: () => [null],
  region: () => REGIONS,
  regionOf: (layout, s) => [s.region],
  placeIn: (layout, s) => layout.nodes.filter(n => n.kind === 'place' && n.parent === s.region).map(n => n.id),
  domainOf: (layout, s) => layout.nodes.filter(n => n.kind === 'domain' && n.parent === s.selection).map(n => n.id),
  parentOf: (layout, s) => [nodeOf(layout, s.selection)?.parent].filter(Boolean),
  destination: layout => destinationsOf(layout),
  memory: () => [MEMORY_ID],
})

// User-operable transitions: the bound is measured over these only.
export const TRANSITIONS = Object.freeze([
  row('stop_button', 'Stop button', 'stop', ARGS.none, () => true,
    [ROOM(714, "label(button('Stop',stop,'roomStop')")]),
  row('stop_keys', 'Pause, BrowserStop or MediaStop key', 'stop', ARGS.none, () => true,
    [ROOM(586, "'Pause'"), INPUT(55, "Pause: ['event', 'stop']")]),
  row('stop_dialog', 'Stop control in All places', 'stop', ARGS.none, dialog,
    [ROOM(345, "c.id==='stop'")]),
  row('resume_view', 'Resume view button (shown only while stopped)', 'resume_view', ARGS.none,
    (layout, s) => s.stopped, [ROOM(645, "button('Resume view',resumeView")]),
  row('open_places', 'All places button', 'open_places', ARGS.none, open,
    [ROOM(631, "button('All places',showPlaces)")]),
  row('choose_row', 'Row in the All places list', 'choose', ARGS.destination, dialog,
    [ROOM(334, 'select(r.id)')]),
  row('dialog_close', '[ × ] in the dialog', 'dismiss', ARGS.none, dialog,
    [ROOM(111, 'modal.close()')]),
  row('dialog_escape', 'Escape in the dialog', 'dismiss', ARGS.none, dialog,
    [ROOM(721, "e.key==='Escape'")]),
  row('dialog_backdrop', 'Click outside the dialog', 'dismiss', ARGS.none, dialog,
    [ROOM(724, 'dismiss()')]),
  row('tree_link', 'World tree / Home Room button', 'tree_link', ARGS.none, open,
    [ROOM(630, "R.treeLink=button('World tree',()=>zone==='Z2'?overview():toRoom())")]),
  row('z0_region_beacon', 'Z0 region beacon', 'pick_region', ARGS.region, inZone('Z0'),
    [ROOM(149, "zone==='Z0'?branch(n.id):select(n.id)")]),
  row('z0_region_list', 'Z0 side list region', 'pick_region', ARGS.region, inZone('Z0'),
    [ROOM(422, "zone==='Z0'?branch(n.id):select(n.id)")]),
  row('z1_place_beacon', 'Z1 place beacon', 'pick_place', ARGS.placeIn, inZone('Z1'),
    [ROOM(149, 'select(n.id)')], true),
  row('z1_place_list', 'Z1 side list place', 'pick_place', ARGS.placeIn, inZone('Z1'),
    [ROOM(422, 'select(n.id)')], true),
  row('z1_overview', '← World tree in the Z1 side panel', 'overview', ARGS.none, inZone('Z1'),
    [ROOM(427, "button('← World tree',overview)")]),
  row('z2_tree_beacon', 'Z2 World tree beacon', 'overview', ARGS.none, inZone('Z2'),
    [ROOM(153, "beacon('tree','World tree',overview")]),
  row('z2_notes_beacon', 'Z2 Notes beacon', 'notes', ARGS.memory, inZone('Z2'),
    [ROOM(154, '()=>select(MEMORY)')], true),
  row('z3_domain', 'Z3 child domain button', 'pick_domain', ARGS.domainOf,
    inZone('Z3', (layout, s) => selKind(layout, s) === 'place'),
    [ROOM(438, "kids.map(d=>button(d.title+' →',()=>select(d.id)))")], true),
  row('z3_parent', 'Z3 ← parent button', 'pick_parent', ARGS.parentOf,
    inZone('Z3', (layout, s) => selKind(layout, s) === 'domain'),
    [ROOM(435, "button('← '+parent.title,()=>select(parent.id))")], true),
  row('z3_region', 'Z3 ← region button', 'pick_region', ARGS.regionOf, inZone('Z3'),
    [ROOM(442, "button('← '+labelFor(parent.region),()=>branch(parent.region))")]),
  row('zoom_in_plus', '+ key', 'zoom_in', ARGS.none, open,
    [ROOM(586, "'+'"), INPUT(54, "'+': ['event', 'zoom_in']")]),
  row('zoom_in_equals', '= key', 'zoom_in', ARGS.none, open,
    [ROOM(586, "'='"), INPUT(54, "'=': ['event', 'zoom_in']")]),
  row('zoom_out_minus', '- key', 'zoom_out', ARGS.none, open,
    [ROOM(586, "'-'"), INPUT(54, "'-': ['event', 'zoom_out']")]),
])

// Typed prompt commands (shell.html #prompt → main.mjs run()). Real user input, but the
// typed words (places, notes, pNN, dNN, aliases) are not shown as targets on screen, so
// they sit outside the bound. Reported as withTyped.
export const TYPED_COMMANDS = Object.freeze([
  row('typed_places', 'Type "places" and press Enter', 'cmd_places', ARGS.none, s => !s.stopped,
    [MAIN(269, 'room?.jump(key)'), MAIN(520, "$('prompt').onsubmit")]),
  row('typed_notes', 'Type "notes" and press Enter', 'cmd_notes', ARGS.none, s => !s.stopped,
    [MAIN(269, 'room?.jump(key)'), MAIN(520, "$('prompt').onsubmit")]),
  row('typed_room_home', 'Type "room home" and press Enter', 'cmd_home', ARGS.none, s => !s.stopped,
    [MAIN(269, 'room?.jump(key)'), MAIN(520, "$('prompt').onsubmit")]),
  row('typed_slot', 'Type a key pNN or dNN and press Enter', 'cmd_slot', ARGS.destination, s => !s.stopped,
    [MAIN(269, 'room?.jump(key)'), MAIN(520, "$('prompt').onsubmit")]),
  row('typed_stop', 'Type "stop" and press Enter', 'stop', ARGS.none, () => true,
    [MAIN(273, "room?.reset('stop')")]),
])

// History controls: a visible, user-operable button whose target is the user's own last Z3 cursor.
// The reducer state above carries no cursor, so a fair edge cannot be drawn: counting "Back to <place>"
// as Z2 -> any destination in one input would shorten the bound falsely, and it never reaches a place
// the user has not already visited by one of the rows above. Recorded here, outside the bound
// (like the typed prompt), so the control is accounted for and its emitter is cited and tested.
export const HISTORY_COMMANDS = Object.freeze([
  row('resume_work', 'Back to <place> in the Home Room nav (shown in Z2 only when a workspace was left)', 'resume_work', ARGS.none,
    (layout, s) => open(s) && s.zone === 'Z2',
    [ROOM(829, "button('Back',()=>enterWork(),'roomResumeWork')")]),
])

// Synthetic events the reducer accepts but no committed person can emit. Not in the bound.
export const PROGRAMMATIC = Object.freeze([
  {id: 'jump_object', event: 'jump', args: 'closed {placeId, domainId}',
    why: 'Only the input stream emits an object jump (voice target). room.input has no committed caller.',
    cites: [INPUT(205, "event('jump'")]},
  {id: 'home_event', event: 'home', args: 'none',
    why: "Home is not in room.mjs INPUT_KEYS, so onInputKey drops it. stage.mjs Home only recentres the camera.",
    cites: [ROOM(586, 'const INPUT_KEYS'), {file: 'spatial/stage.mjs', line: 185, token: "e.key==='Home'"}]},
])

const stateKey = s => `${s.stopped ? 1 : 0}|${s.zone}|${s.region ?? ''}|${s.selection}|${s.dialog ? 1 : 0}`
const copyState = s => ({stopped: s.stopped, zone: s.zone, region: s.region, selection: s.selection, dialog: s.dialog})
const homeState = () => ({stopped: false, zone: 'Z2', region: null, selection: HOME_ID, dialog: false})

export function startState(layout, start) {
  if (start === 'Z2' || start === HOME_ID) return homeState()
  if (start === 'Z0') return {...homeState(), zone: 'Z0'}
  if (typeof start === 'string' && start.startsWith('Z1:')) return {...homeState(), zone: 'Z1', region: start.slice(3)}
  const node = nodeOf(layout, start)
  return node ? {stopped: false, zone: 'Z3', region: node.region, selection: start, dialog: false} : homeState()
}
function atDestination(state, dest) {
  if (state.stopped || state.dialog) return false
  return dest === HOME_ID ? state.zone === 'Z2' && state.selection === HOME_ID
    : state.zone === 'Z3' && state.selection === dest
}
function selectId(layout, id) {
  const node = nodeOf(layout, id)
  if (!node || (node.kind !== 'place' && node.kind !== 'domain')) return null
  return id === HOME_ID ? homeState() : {stopped: false, zone: 'Z3', region: node.region, selection: id, dialog: false}
}

export function applyNav(layout, state, event, arg = null) {
  const next = copyState(state)
  if (event === 'stop') return {...next, stopped: true, dialog: false}
  if (event === 'resume_view') return next.stopped ? {...next, stopped: false} : next
  if (next.stopped) return next
  if (event === 'dismiss') return {...next, dialog: false}
  if (event === 'open_places' || event === 'cmd_places') return {...next, dialog: true}
  if (event === 'choose' && next.dialog) return selectId(layout, arg) ?? next
  if (event === 'cmd_slot' || event === 'jump') {
    return selectId(layout, event === 'jump' ? (arg?.domainId || arg?.placeId) : arg) ?? next
  }
  if (next.dialog) return next
  if (event === 'tree_link') return next.zone === 'Z2' ? {...next, zone: 'Z0', region: null, dialog: false} : homeState()
  if (event === 'overview' && (next.zone === 'Z1' || next.zone === 'Z2')) return {...next, zone: 'Z0', region: null}
  if (event === 'pick_region' && REGIONS.includes(arg) && (next.zone === 'Z0' || next.zone === 'Z3')) {
    return {...next, zone: 'Z1', region: arg}
  }
  if (event === 'pick_place' && next.zone === 'Z1') return selectId(layout, arg) ?? next
  if ((event === 'notes' || event === 'cmd_notes') && (event === 'cmd_notes' || next.zone === 'Z2')) {
    return selectId(layout, MEMORY_ID) ?? next
  }
  if (event === 'pick_domain' && next.zone === 'Z3') return selectId(layout, arg) ?? next
  if (event === 'pick_parent' && next.zone === 'Z3') return selectId(layout, arg) ?? next
  if (event === 'cmd_home' || event === 'home') return homeState()
  if (event === 'zoom_in' || event === 'zoom_out') {
    let zone = ZOOMS[event === 'zoom_in' ? Math.min(3, ZOOMS.indexOf(next.zone) + 1) : Math.max(0, ZOOMS.indexOf(next.zone) - 1)]
    if (zone === 'Z1' && !next.region) zone = event === 'zoom_in' ? 'Z2' : 'Z0'
    if (zone === next.zone) return next
    if (zone === 'Z0') return {...next, zone: 'Z0', region: null}
    if (zone === 'Z1') return {...next, zone: 'Z1'}
    if (zone === 'Z2') return homeState()
    if (next.selection !== HOME_ID) return selectId(layout, next.selection) ?? next
  }
  return next
}
function movesOf(layout, state, rows) {
  const shown = shownNodes(layout, focusOf(state)).shown, moves = []
  for (const r of rows) {
    if (!r.when(layout, state)) continue
    for (const arg of r.args(layout, state)) {
      if (r.gated && !shown.includes(arg)) continue
      moves.push([r.event, arg])
    }
  }
  return moves
}

function bfs(layout, start, rows) {
  const origin = startState(layout, start), dist = new Map([[stateKey(origin), 0]]), queue = [origin]
  for (let i = 0; i < queue.length; i++) {
    const state = queue[i], d = dist.get(stateKey(state))
    for (const [event, arg] of movesOf(layout, state, rows)) {
      const next = applyNav(layout, state, event, arg), key = stateKey(next)
      if (dist.has(key)) continue
      dist.set(key, d + 1); queue.push(next)
    }
  }
  return dist
}

function measure(layout, rows) {
  const destinations = destinationsOf(layout), starts = startStates(layout), pairs = [], worstPairs = []
  let worst = 0
  for (const start of starts) {
    const dist = bfs(layout, start, rows)
    for (const destination of destinations) {
      let inputs = Infinity
      for (const [key, d] of dist) {
        const [stopped, zone, region, selection, dialog] = key.split('|')
        const state = {stopped: stopped === '1', zone, region: region || null, selection, dialog: dialog === '1'}
        if (atDestination(state, destination) && d < inputs) inputs = d
      }
      if (!Number.isFinite(inputs)) inputs = null
      pairs.push({start, destination, inputs})
      if (inputs != null && inputs > worst) worst = inputs
    }
  }
  for (const pair of pairs) if (pair.inputs === worst) worstPairs.push(pair)
  return {starts, destinations, pairs, worst, worstPairs}
}

export function reachability(layout) {
  const measured = measure(layout, TRANSITIONS)
  const typed = measure(layout, [...TRANSITIONS, ...TYPED_COMMANDS])
  const met = measured.worst <= INPUT_GATE
  return {ok: true, gate: INPUT_GATE, starts: measured.starts, destinations: measured.destinations,
    pairs: measured.pairs, worst: measured.worst, worstPair: measured.worstPairs[0] ?? null,
    worstPairs: measured.worstPairs, met, table: TRANSITIONS, typed: TYPED_COMMANDS, history: HISTORY_COMMANDS, programmatic: PROGRAMMATIC,
    withTyped: {worst: typed.worst, worstPairs: typed.worstPairs}}
}

export function overflowReport(layout) {
  return layout.overflow.map(item => ({...item, reachable: item.rings.flat()}))
}
export {LINK_KINDS}

