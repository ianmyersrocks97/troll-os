import {canRetryKioskRead} from '../kiosk-bridge.mjs'
import catalog from './world.json' with {type: 'json'}

const reference = catalog.world
const regions = Object.keys(reference.regions)
const controlIds = catalog.menus['edition.pantheon'].seven_controls
const domainParents = new Map(reference.domains.map(slot => [slot.slot_id, slot.place_id]))

export const WORLD_THEMES = Object.freeze(Object.keys(catalog.titles))
export const WORLD_EDITIONS = Object.freeze(Object.keys(catalog.menus).map(id => id.slice(8)))

// Compatibility mappings from Focus 21 H0a. The row order is the legacy index.
const aliasRows = [
  ['hive_core', 'slot:place:P01'],
  ['creative_studio', 'slot:place:P04'],
  ['nav_browser', 'slot:domain:D03'],
  ['notes_archive', 'slot:place:P05'],
  ['system_telemetry', 'slot:place:P12'],
  ['file_trunk', 'slot:place:P05'],
  ['security_vault', 'slot:place:P10'],
  ['arcade_games', 'slot:place:P04'],
  ['sound_audio', 'slot:domain:D01'],
  ['comms_harbor', 'slot:domain:D09'],
  ['backup_history', null],
  ['kernel_drivers', null],
  ['terminal_forge', 'slot:domain:D05'],
]
const aliases = new Map(aliasRows)
export const SPATIAL_ALIASES = Object.freeze(aliasRows.filter(([, id]) => id).map(([alias]) => alias))

function requireWorld(condition, field) {
  if (!condition) throw new TypeError(`Invalid spatial world: ${field}`)
}

function hasKeys(value, keys) {
  return value !== null && typeof value === 'object' && !Array.isArray(value) &&
    Object.keys(value).length === keys.length && keys.every(key => Object.hasOwn(value, key))
}

function validTitle(value) {
  return typeof value === 'string' && value.length <= catalog.labelLimit * 2 &&
    [...value].length <= catalog.labelLimit &&
    !!value.replace(/[\s\p{Cf}]/gu, '') &&
    !/[\p{Cc}\p{Cs}]|<\s*\/?\s*[a-z!]/iu.test(value)
}

function indexSlots(rows, trusted, fields, subset = false) {
  requireWorld(Array.isArray(rows) && rows.length <= trusted.length &&
    (subset || rows.length === trusted.length), 'slot count')
  const expected = new Map(trusted.map(row => [row.slot_id, row]))
  const indexed = new Map()
  for (const row of rows) {
    const source = expected.get(row?.slot_id)
    requireWorld(source && !indexed.has(row.slot_id), 'slot membership')
    requireWorld(fields.every(key => row[key] === source[key]), row.slot_id)
    requireWorld(validTitle(row.title), `${row.slot_id} title`)
    indexed.set(row.slot_id, row)
  }
  return indexed
}

function exactIds(values, expected) {
  return Array.isArray(values) && values.length === expected.length &&
    expected.every(id => values.includes(id))
}

const slotFields = ['key', 'plain_name']
const placeFields = [...slotFields, 'region', 'required']
const seatFields = [...slotFields, 'job', 'lock', 'advanced']

/**
 * Project the coordinator's World Mapper response. The generated catalog bounds topology
 * and edition membership, while menus select which places and seats to display.
 * A control's reachable value describes navigation only. A seat's lock is its original
 * catalog string ('locked', 'split' or 'open'), and its job/advanced values are metadata.
 */
export function projectWorld(response) {
  const {menus, world_map: world, pack: theme, edition: editionId} = response ?? {}
  requireWorld(response?.ok === true && WORLD_THEMES.includes(theme) &&
    typeof editionId === 'string' && Object.hasOwn(catalog.menus, editionId), 'response')
  const editionMenu = catalog.menus[editionId]
  requireWorld(world?.pack === theme && world.slots_version === reference.slots_version &&
    hasKeys(world.counts, Object.keys(reference.counts)) &&
    Object.entries(reference.counts).every(([id, count]) => world.counts[id] === count),
  'map version or counts')
  requireWorld(menus?.pack === theme && menus.edition === editionId &&
    menus.max_level === editionMenu.max_level, 'menu edition')
  requireWorld(hasKeys(world.regions, regions) && hasKeys(menus.regions, regions), 'regions')

  const globallyListedDomains = indexSlots(world.domains, reference.domains, [...slotFields, 'place_id'])
  const menuDomains = indexSlots(menus.domains, editionMenu.domains, slotFields)
  const menuSeats = indexSlots(menus.positions, editionMenu.positions, seatFields, true)
  const places = []
  const positions = []
  const domains = []
  for (const region of regions) {
    const all = world.regions[region]
    requireWorld(all?.region === region, 'region identity')
    const trustedPlaces = reference.regions[region].places
    const worldPlaces = indexSlots(all.places, trustedPlaces, placeFields)
    const visiblePlaces = indexSlots(menus.regions[region], editionMenu.regions[region], placeFields, true)
    for (const place of trustedPlaces) {
      const live = worldPlaces.get(place.slot_id)
      const visible = visiblePlaces.get(place.slot_id)
      const seats = indexSlots(live.positions, place.positions, seatFields)
      const children = indexSlots(live.domains, place.domains, slotFields)
      const controls = controlIds.filter(id => editionMenu.controls[id].place_id === place.slot_id)
      if (visible) {
        requireWorld(visible.title === live.title && exactIds(visible.controls, controls), 'place menu')
        places.push({...slotRecord(live, region, null), required: live.required, controls})
      }
      for (const seat of place.positions) {
        const row = seats.get(seat.slot_id)
        const menu = menuSeats.get(seat.slot_id)
        requireWorld(!menu || menu.title === row.title, 'position menu')
        if (visible && menu) positions.push(seatRecord(row, region, place.slot_id))
      }
      for (const child of place.domains) {
        const row = children.get(child.slot_id)
        requireWorld(globallyListedDomains.get(child.slot_id).title === row.title &&
          menuDomains.get(child.slot_id).title === row.title, 'domain menu')
        if (visible) domains.push(slotRecord(row, region, place.slot_id))
      }
    }
  }
  const visibleTitles = new Map(places.map(place => [place.id, place.title]))
  requireWorld(exactIds(menus.seven_controls, controlIds) && hasKeys(menus.controls, controlIds), 'controls')
  const controls = Object.fromEntries(controlIds.map(id => {
    const {place_id: placeId, label} = editionMenu.controls[id]
    const live = menus.controls[id]
    const placeTitle = visibleTitles.get(placeId)
    requireWorld(placeTitle && live?.control === id && live.place_id === placeId &&
      live.label === label && live.place_title === placeTitle && live.reachable === true, 'control host')
    return [id, {id, label, placeId, placeTitle, reachable: true}]
  }))
  return {places, domains, positions, regions: [...regions], theme, edition: editionId.slice(8), controls}
}

function slotRecord(slot, region, parent, title = slot.title) {
  return {id: slot.slot_id, key: slot.key, title, plain: slot.plain_name, region, parent}
}

function seatRecord(seat, region, parent, title = seat.title) {
  return {...slotRecord(seat, region, parent, title), job: seat.job, lock: seat.lock, advanced: seat.advanced}
}

/** Offline visualization derived from the same Python World Mapper and edition menus. */
export function offlineWorld(theme = 'plain', edition = 'pantheon') {
  requireWorld(WORLD_THEMES.includes(theme) && WORLD_EDITIONS.includes(edition), 'offline theme or edition')
  const menus = catalog.menus[`edition.${edition}`]
  const seats = new Set(menus.positions.map(seat => seat.slot_id))
  const titles = catalog.titles[theme]
  const title = slot => titles[slot.slot_id] ?? slot.title
  const places = []
  const domains = []
  const positions = []
  for (const region of regions) {
    const visible = new Map(menus.regions[region].map(place => [place.slot_id, place]))
    for (const place of reference.regions[region].places) {
      const scenePlace = visible.get(place.slot_id)
      if (!scenePlace) continue
      places.push({...slotRecord(place, region, null, title(place)), required: place.required, controls: [...scenePlace.controls]})
      for (const domain of place.domains) domains.push(slotRecord(domain, region, place.slot_id, title(domain)))
      for (const seat of place.positions) {
        if (seats.has(seat.slot_id)) positions.push(seatRecord(seat, region, place.slot_id, title(seat)))
      }
    }
  }
  const controls = Object.fromEntries(controlIds.map(id => {
    const {label, place_id: placeId, place_title: plain, reachable} = menus.controls[id]
    return [id, {id, label, placeId, placeTitle: titles[placeId] ?? plain, reachable}]
  }))
  return {places, domains, positions, regions: [...regions], theme, edition, controls}
}

/** Return a visible canonical target, or null for unknown/deferred/unavailable aliases. */
export function resolveAlias(world, alias) {
  const id = Number.isInteger(alias) ? aliasRows[alias]?.[1] : aliases.get(alias)
  if (!id || !Array.isArray(world?.places) || !Array.isArray(world.domains)) return null
  const parent = domainParents.get(id)
  if (parent && !world.domains.some(item => item?.id === id && item.parent === parent)) return null
  const placeId = parent ?? id
  return world.places.some(item => item?.id === placeId) ? {placeId, domainId: parent ? id : null} : null
}

// A marked kiosk can paint before its isolated transport is installed. Never use
// the offline menu in that interval. The native bridge can be ready several
// seconds before the Coordinator. Back off on transient read errors only.
// The transport has its own 8 s deadline per request. Closing or resetting the
// room revokes the waiter, retry and every late response together.
export function readLiveWorld(coordinator, theme, receive) {
  const kiosk = coordinator.isKiosk?.() === true
  const delays = [1000, 2000, 4000, 4000, 4000, 4000]
  let active = true, unsubscribe, retry
  const timeout = setTimeout(() => finish(null), kiosk ? 20000 : 4000)
  function cancel() {
    active = false
    clearTimeout(timeout)
    clearTimeout(retry)
    unsubscribe?.()
    unsubscribe = null
  }
  function finish(world) {
    if (!active) return
    cancel()
    receive(world)
  }
  async function request(attempt = 0) {
    if (!active) return
    let data
    try {
      data = await coordinator.getSlotsWorld(theme)
    } catch (error) {
      if (kiosk && active && attempt < delays.length && canRetryKioskRead(error)) {
        retry = setTimeout(() => request(attempt + 1), delays[attempt])
      } else finish(null)
      return
    }
    if (!active) return
    let world
    try { world = projectWorld(data) } catch { finish(null); return }
    finish(world)
  }
  if (kiosk) unsubscribe = coordinator.whenReady(() => request())
  else request()
  return cancel
}
