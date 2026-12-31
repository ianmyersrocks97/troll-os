// 2D-to-3D Slot Grid Customizer, 10 Core Archetype Props, Starter Intro Tools, and sector_layout.json Manifest.
// Pure ES module: zero DOM or network dependencies. All anchors are pre-validated for zero spatial collision.

const SECTOR_ID_RE = /^[a-z0-9_]{2,40}$/
const TOOL_ID_RE = /^[a-z0-9_:-]{2,64}$/
const HEX_COLOR_RE = /^#[0-9a-fA-F]{6}$/
const CONTROL_CHAR_RE = /[\x00-\x1f\x7f-\x9f]/

export const ARCHETYPE_REGISTRY = Object.freeze([
  Object.freeze({id: 'ledger_desk', label: 'Ledger Desk', verb: 'writing_sorting', icon: '[$]', defaultAccent: '#50E3C2', summary: 'Desk with ledger and calculator for budgets and spreadsheets.'}),
  Object.freeze({id: 'wall_board', label: 'Wall Board', verb: 'pinning_checking', icon: '[#]', defaultAccent: '#4A90E2', summary: 'Pinboard and calendar frame for schedules and plans.'}),
  Object.freeze({id: 'light_table', label: 'Light Table', verb: 'sketching_inspecting', icon: '[*]', defaultAccent: '#FF9F68', summary: 'Drafting and photo table for editing and visual design.'}),
  Object.freeze({id: 'media_console', label: 'Media Console', verb: 'tuning_listening', icon: '[>]', defaultAccent: '#C084FC', summary: 'Speaker and screen stand for music, podcasts, and video.'}),
  Object.freeze({id: 'craft_workbench', label: 'Craft Workbench', verb: 'forging_assembling', icon: '[+]', defaultAccent: '#F5B971', summary: 'Modular tool bench for DIY guides, 3D parts, and code.'}),
  Object.freeze({id: 'bookshelf_nook', label: 'Bookshelf Nook', verb: 'reading_flipping', icon: '[=]', defaultAccent: '#7BDFF2', summary: 'Reading podium and shelves for docs, notes, and study.'}),
  Object.freeze({id: 'comms_pedestal', label: 'Comms Pedestal', verb: 'signaling_talking', icon: '[@]', defaultAccent: '#6FF0DA', summary: 'Signal console for family chat, mail, and calls.'}),
  Object.freeze({id: 'kitchen_counter', label: 'Kitchen Counter', verb: 'prepping_timing', icon: '[~]', defaultAccent: '#F6D365', summary: 'Prep block and timer display for recipes and groceries.'}),
  Object.freeze({id: 'archive_vault', label: 'Archive Vault', verb: 'filing_locking', icon: '[%]', defaultAccent: '#9FA8DA', summary: 'Filing cabinet and safe for backups and local files.'}),
  Object.freeze({id: 'omni_terminal', label: 'Omni Terminal', verb: 'channeling_tapping', icon: '[O]', defaultAccent: '#B388FF', summary: 'Universal fallback terminal for any custom Trolley tool.'}),
])

export const ARCHETYPE_MAP = Object.freeze(
  Object.fromEntries(ARCHETYPE_REGISTRY.map(a => [a.id, a]))
)

export const SECTOR_THEMES = Object.freeze({
  warm_wood_modern: Object.freeze({id: 'warm_wood_modern', label: 'Warm Wood Modern', accent: '#FFC27A', surface: '#231A14'}),
  arcane: Object.freeze({id: 'arcane', label: 'Arcane', accent: '#AB74FF', surface: '#17102E'}),
  steampunk: Object.freeze({id: 'steampunk', label: 'Steampunk', accent: '#E6B36A', surface: '#241B14'}),
  midnight_glass: Object.freeze({id: 'midnight_glass', label: 'Midnight Glass', accent: '#6FF0DA', surface: '#0E1726'}),
})

export const STARTER_TOOLS = Object.freeze([
  Object.freeze({
    tool_id: 'family_calendar',
    display_name: 'Family Calendar',
    archetype_id: 'wall_board',
    accent_color: '#4A90E2',
    sector_hint: 'living_hub',
    summary: 'Shared week view for reminders and household events.',
    tier_2d: Object.freeze({icon_svg: 'assets/2d/icons/calendar.svg', widget_component: 'CalendarCompactTile', accent_color: '#4A90E2'}),
    tier_2_5d: Object.freeze({card_template: 'glass_depth_card', foreground_layer: 'assets/2_5d/calendar_fg.png', background_layer: 'assets/2_5d/calendar_bg.png', status_badge_style: 'pulse_dot'}),
    tier_3d: Object.freeze({archetype_id: 'wall_board', fallback_archetype_id: 'omni_terminal', interaction_verb: 'pinning_checking', decal_texture: 'assets/2d/icons/calendar.svg'}),
  }),
  Object.freeze({
    tool_id: 'trolley_custom_bill_tracker',
    display_name: 'Monthly Bills',
    archetype_id: 'ledger_desk',
    accent_color: '#50E3C2',
    sector_hint: 'finance_hub',
    summary: 'Simple recurring bill list with local receipt notes.',
    tier_2d: Object.freeze({icon_svg: 'assets/2d/icons/ledger.svg', widget_component: 'LedgerCompactTile', accent_color: '#50E3C2'}),
    tier_2_5d: Object.freeze({card_template: 'glass_depth_card', foreground_layer: 'assets/2_5d/ledger_fg.png', background_layer: 'assets/2_5d/ledger_bg.png', status_badge_style: 'pulse_dot'}),
    tier_3d: Object.freeze({archetype_id: 'ledger_desk', fallback_archetype_id: 'omni_terminal', interaction_verb: 'writing_sorting', decal_texture: 'assets/2d/icons/ledger.svg'}),
  }),
  Object.freeze({
    tool_id: 'quick_notes',
    display_name: 'Quick Notes',
    archetype_id: 'bookshelf_nook',
    accent_color: '#7BDFF2',
    sector_hint: 'living_hub',
    summary: 'Scratchpad for quick thoughts, lists, and saved snippets.',
    tier_2d: Object.freeze({icon_svg: 'assets/2d/icons/notes.svg', widget_component: 'NotesCompactTile', accent_color: '#7BDFF2'}),
    tier_2_5d: Object.freeze({card_template: 'glass_depth_card', foreground_layer: 'assets/2_5d/notes_fg.png', background_layer: 'assets/2_5d/notes_bg.png', status_badge_style: 'pulse_dot'}),
    tier_3d: Object.freeze({archetype_id: 'bookshelf_nook', fallback_archetype_id: 'omni_terminal', interaction_verb: 'reading_flipping', decal_texture: 'assets/2d/icons/notes.svg'}),
  }),
  Object.freeze({
    tool_id: 'photo_viewer',
    display_name: 'Photo Viewer',
    archetype_id: 'light_table',
    accent_color: '#FF9F68',
    sector_hint: 'media_studio',
    summary: 'Browse and organize family photos locally.',
    tier_2d: Object.freeze({icon_svg: 'assets/2d/icons/photo.svg', widget_component: 'PhotoCompactTile', accent_color: '#FF9F68'}),
    tier_2_5d: Object.freeze({card_template: 'glass_depth_card', foreground_layer: 'assets/2_5d/photo_fg.png', background_layer: 'assets/2_5d/photo_bg.png', status_badge_style: 'pulse_dot'}),
    tier_3d: Object.freeze({archetype_id: 'light_table', fallback_archetype_id: 'omni_terminal', interaction_verb: 'sketching_inspecting', decal_texture: 'assets/2d/icons/photo.svg'}),
  }),
  Object.freeze({
    tool_id: 'media_player',
    display_name: 'Media Player',
    archetype_id: 'media_console',
    accent_color: '#C084FC',
    sector_hint: 'living_hub',
    summary: 'Play local music, podcasts, and home video clips.',
    tier_2d: Object.freeze({icon_svg: 'assets/2d/icons/media.svg', widget_component: 'MediaCompactTile', accent_color: '#C084FC'}),
    tier_2_5d: Object.freeze({card_template: 'glass_depth_card', foreground_layer: 'assets/2_5d/media_fg.png', background_layer: 'assets/2_5d/media_bg.png', status_badge_style: 'pulse_dot'}),
    tier_3d: Object.freeze({archetype_id: 'media_console', fallback_archetype_id: 'omni_terminal', interaction_verb: 'tuning_listening', decal_texture: 'assets/2d/icons/media.svg'}),
  }),
  Object.freeze({
    tool_id: 'recipe_timer',
    display_name: 'Recipe & Timer',
    archetype_id: 'kitchen_counter',
    accent_color: '#F6D365',
    sector_hint: 'kitchen_board',
    summary: 'Keep recipes readable and run spoken kitchen timers.',
    tier_2d: Object.freeze({icon_svg: 'assets/2d/icons/kitchen.svg', widget_component: 'KitchenCompactTile', accent_color: '#F6D365'}),
    tier_2_5d: Object.freeze({card_template: 'glass_depth_card', foreground_layer: 'assets/2_5d/kitchen_fg.png', background_layer: 'assets/2_5d/kitchen_bg.png', status_badge_style: 'pulse_dot'}),
    tier_3d: Object.freeze({archetype_id: 'kitchen_counter', fallback_archetype_id: 'omni_terminal', interaction_verb: 'prepping_timing', decal_texture: 'assets/2d/icons/kitchen.svg'}),
  }),
  Object.freeze({
    tool_id: 'file_vault',
    display_name: 'File Vault',
    archetype_id: 'archive_vault',
    accent_color: '#9FA8DA',
    sector_hint: 'finance_hub',
    summary: 'Open backups, local folders, and safety receipts.',
    tier_2d: Object.freeze({icon_svg: 'assets/2d/icons/vault.svg', widget_component: 'VaultCompactTile', accent_color: '#9FA8DA'}),
    tier_2_5d: Object.freeze({card_template: 'glass_depth_card', foreground_layer: 'assets/2_5d/vault_fg.png', background_layer: 'assets/2_5d/vault_bg.png', status_badge_style: 'pulse_dot'}),
    tier_3d: Object.freeze({archetype_id: 'archive_vault', fallback_archetype_id: 'omni_terminal', interaction_verb: 'filing_locking', decal_texture: 'assets/2d/icons/vault.svg'}),
  }),
  Object.freeze({
    tool_id: 'family_chat',
    display_name: 'Family Comms',
    archetype_id: 'comms_pedestal',
    accent_color: '#6FF0DA',
    sector_hint: 'living_hub',
    summary: 'Local check-in board for family messages and calls.',
    tier_2d: Object.freeze({icon_svg: 'assets/2d/icons/comms.svg', widget_component: 'CommsCompactTile', accent_color: '#6FF0DA'}),
    tier_2_5d: Object.freeze({card_template: 'glass_depth_card', foreground_layer: 'assets/2_5d/comms_fg.png', background_layer: 'assets/2_5d/comms_bg.png', status_badge_style: 'pulse_dot'}),
    tier_3d: Object.freeze({archetype_id: 'comms_pedestal', fallback_archetype_id: 'omni_terminal', interaction_verb: 'signaling_talking', decal_texture: 'assets/2d/icons/comms.svg'}),
  }),
  Object.freeze({
    tool_id: 'creative_scratchpad',
    display_name: 'Creative Scratchpad',
    archetype_id: 'craft_workbench',
    accent_color: '#F5B971',
    sector_hint: 'media_studio',
    summary: 'Draft ideas, quick layouts, and maker project steps.',
    tier_2d: Object.freeze({icon_svg: 'assets/2d/icons/craft.svg', widget_component: 'CraftCompactTile', accent_color: '#F5B971'}),
    tier_2_5d: Object.freeze({card_template: 'glass_depth_card', foreground_layer: 'assets/2_5d/craft_fg.png', background_layer: 'assets/2_5d/craft_bg.png', status_badge_style: 'pulse_dot'}),
    tier_3d: Object.freeze({archetype_id: 'craft_workbench', fallback_archetype_id: 'omni_terminal', interaction_verb: 'forging_assembling', decal_texture: 'assets/2d/icons/craft.svg'}),
  }),
  Object.freeze({
    tool_id: 'omni_custom_tool',
    display_name: 'Custom Trolley Tool',
    archetype_id: 'omni_terminal',
    accent_color: '#B388FF',
    sector_hint: 'living_hub',
    summary: 'Universal fallback slot for any workflow built by Trolley.',
    tier_2d: Object.freeze({icon_svg: 'assets/2d/icons/omni.svg', widget_component: 'OmniCompactTile', accent_color: '#B388FF'}),
    tier_2_5d: Object.freeze({card_template: 'glass_depth_card', foreground_layer: 'assets/2_5d/omni_fg.png', background_layer: 'assets/2_5d/omni_bg.png', status_badge_style: 'pulse_dot'}),
    tier_3d: Object.freeze({archetype_id: 'omni_terminal', fallback_archetype_id: 'omni_terminal', interaction_verb: 'channeling_tapping', decal_texture: 'assets/2d/icons/omni.svg'}),
  }),
])

const TOOL_MAP = new Map(STARTER_TOOLS.map(t => [t.tool_id, t]))

export function resolveArchetypeId(archetypeId) {
  if (typeof archetypeId === 'string' && Object.hasOwn(ARCHETYPE_MAP, archetypeId)) {
    return archetypeId
  }
  return 'omni_terminal'
}

// Pre-validated collision-free 3D slot anchors (pairwise distance >= 2.4m, bounded inside [-8, 8]).
export const SECTOR_PRESETS = Object.freeze({
  living_hub: Object.freeze({
    sector_id: 'living_hub',
    label: 'Living Hub',
    theme: 'warm_wood_modern',
    slot_count: 6,
    anchors: Object.freeze([
      Object.freeze({slot_index: 0, x: -4.8, y: 0, z: -3.2, yaw: 0.42}),
      Object.freeze({slot_index: 1, x: 0.0, y: 0, z: -4.4, yaw: 0.0}),
      Object.freeze({slot_index: 2, x: 4.8, y: 0, z: -3.2, yaw: -0.42}),
      Object.freeze({slot_index: 3, x: -4.8, y: 0, z: 2.8, yaw: 2.72}),
      Object.freeze({slot_index: 4, x: 0.0, y: 0, z: 4.0, yaw: 3.14}),
      Object.freeze({slot_index: 5, x: 4.8, y: 0, z: 2.8, yaw: -2.72}),
    ]),
    slots: Object.freeze([
      Object.freeze({slot_index: 0, tool_id: 'family_calendar', archetype_id: 'wall_board', accent_color: '#4A90E2', custom_label: 'Family Week'}),
      Object.freeze({slot_index: 1, tool_id: 'trolley_custom_bill_tracker', archetype_id: 'ledger_desk', accent_color: '#50E3C2', custom_label: 'Monthly Bills'}),
      Object.freeze({slot_index: 2, tool_id: 'media_player', archetype_id: 'media_console', accent_color: '#C084FC', custom_label: 'Media Player'}),
      Object.freeze({slot_index: 3, tool_id: 'quick_notes', archetype_id: 'bookshelf_nook', accent_color: '#7BDFF2', custom_label: 'Quick Notes'}),
      Object.freeze({slot_index: 4, tool_id: 'family_chat', archetype_id: 'comms_pedestal', accent_color: '#6FF0DA', custom_label: 'Family Comms'}),
      Object.freeze({slot_index: 5, tool_id: 'omni_custom_tool', archetype_id: 'omni_terminal', accent_color: '#B388FF', custom_label: 'Trolley Hub'}),
    ]),
  }),
  finance_hub: Object.freeze({
    sector_id: 'finance_hub',
    label: 'Finance Hub',
    theme: 'midnight_glass',
    slot_count: 4,
    anchors: Object.freeze([
      Object.freeze({slot_index: 0, x: -3.6, y: 0, z: -2.8, yaw: 0.35}),
      Object.freeze({slot_index: 1, x: 3.6, y: 0, z: -2.8, yaw: -0.35}),
      Object.freeze({slot_index: 2, x: -3.6, y: 0, z: 2.8, yaw: 2.79}),
      Object.freeze({slot_index: 3, x: 3.6, y: 0, z: 2.8, yaw: -2.79}),
    ]),
    slots: Object.freeze([
      Object.freeze({slot_index: 0, tool_id: 'trolley_custom_bill_tracker', archetype_id: 'ledger_desk', accent_color: '#50E3C2', custom_label: 'Monthly Bills'}),
      Object.freeze({slot_index: 1, tool_id: 'file_vault', archetype_id: 'archive_vault', accent_color: '#9FA8DA', custom_label: 'Tax Vault'}),
      Object.freeze({slot_index: 2, tool_id: 'family_calendar', archetype_id: 'wall_board', accent_color: '#4A90E2', custom_label: 'Due Dates'}),
      Object.freeze({slot_index: 3, tool_id: 'quick_notes', archetype_id: 'bookshelf_nook', accent_color: '#7BDFF2', custom_label: 'Budget Notes'}),
    ]),
  }),
  media_studio: Object.freeze({
    sector_id: 'media_studio',
    label: 'Media Studio',
    theme: 'arcane',
    slot_count: 4,
    anchors: Object.freeze([
      Object.freeze({slot_index: 0, x: -3.8, y: 0, z: -2.8, yaw: 0.38}),
      Object.freeze({slot_index: 1, x: 3.8, y: 0, z: -2.8, yaw: -0.38}),
      Object.freeze({slot_index: 2, x: -3.8, y: 0, z: 2.8, yaw: 2.76}),
      Object.freeze({slot_index: 3, x: 3.8, y: 0, z: 2.8, yaw: -2.76}),
    ]),
    slots: Object.freeze([
      Object.freeze({slot_index: 0, tool_id: 'photo_viewer', archetype_id: 'light_table', accent_color: '#FF9F68', custom_label: 'Photo Table'}),
      Object.freeze({slot_index: 1, tool_id: 'media_player', archetype_id: 'media_console', accent_color: '#C084FC', custom_label: 'Sound Deck'}),
      Object.freeze({slot_index: 2, tool_id: 'creative_scratchpad', archetype_id: 'craft_workbench', accent_color: '#F5B971', custom_label: 'Craft Bench'}),
      Object.freeze({slot_index: 3, tool_id: 'file_vault', archetype_id: 'archive_vault', accent_color: '#9FA8DA', custom_label: 'Media Vault'}),
    ]),
  }),
  kitchen_board: Object.freeze({
    sector_id: 'kitchen_board',
    label: 'Kitchen Board',
    theme: 'warm_wood_modern',
    slot_count: 4,
    anchors: Object.freeze([
      Object.freeze({slot_index: 0, x: -3.4, y: 0, z: -2.6, yaw: 0.34}),
      Object.freeze({slot_index: 1, x: 3.4, y: 0, z: -2.6, yaw: -0.34}),
      Object.freeze({slot_index: 2, x: -3.4, y: 0, z: 2.6, yaw: 2.8}),
      Object.freeze({slot_index: 3, x: 3.4, y: 0, z: 2.6, yaw: -2.8}),
    ]),
    slots: Object.freeze([
      Object.freeze({slot_index: 0, tool_id: 'recipe_timer', archetype_id: 'kitchen_counter', accent_color: '#F6D365', custom_label: 'Prep & Timer'}),
      Object.freeze({slot_index: 1, tool_id: 'family_calendar', archetype_id: 'wall_board', accent_color: '#4A90E2', custom_label: 'Meal Plan'}),
      Object.freeze({slot_index: 2, tool_id: 'quick_notes', archetype_id: 'bookshelf_nook', accent_color: '#7BDFF2', custom_label: 'Grocery List'}),
      Object.freeze({slot_index: 3, tool_id: 'media_player', archetype_id: 'media_console', accent_color: '#C084FC', custom_label: 'Kitchen Music'}),
    ]),
  }),
})

function sanitizeLabel(value) {
  if (typeof value !== 'string' || CONTROL_CHAR_RE.test(value)) {
    throw new Error('custom_label must be a plain string without control characters.')
  }
  const clean = value.replace(/\s+/g, ' ').trim()
  if (clean.length < 1 || clean.length > 48) {
    throw new Error('custom_label must be 1 to 48 characters.')
  }
  return clean
}

function normalizeSlotEntry(raw, {allowFallbackArchetype = false} = {}) {
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) {
    throw new Error('Each slot must be an object.')
  }
  if (!Number.isInteger(raw.slot_index) || raw.slot_index < 0 || raw.slot_index > 7) {
    throw new Error('slot_index must be an integer between 0 and 7.')
  }
  if (typeof raw.tool_id !== 'string' || !TOOL_ID_RE.test(raw.tool_id)) {
    throw new Error(`Invalid tool_id: ${String(raw.tool_id)}`)
  }
  let archetypeId = raw.archetype_id
  if (typeof archetypeId !== 'string' || !Object.hasOwn(ARCHETYPE_MAP, archetypeId)) {
    if (allowFallbackArchetype) {
      archetypeId = 'omni_terminal'
    } else {
      throw new Error(`Unknown archetype_id: ${String(raw.archetype_id)}`)
    }
  }
  if (typeof raw.accent_color !== 'string' || !HEX_COLOR_RE.test(raw.accent_color)) {
    throw new Error(`accent_color must be a #RRGGBB hex string: ${String(raw.accent_color)}`)
  }
  const customLabel = sanitizeLabel(raw.custom_label)
  return {
    slot_index: raw.slot_index,
    tool_id: raw.tool_id,
    archetype_id: archetypeId,
    accent_color: raw.accent_color.toUpperCase(),
    custom_label: customLabel,
  }
}

export function validateSectorLayout(raw, {allowFallbackArchetype = false, allowEmpty = false} = {}) {
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) {
    throw new Error('Sector layout manifest must be an object.')
  }
  if (typeof raw.sector_id !== 'string' || !SECTOR_ID_RE.test(raw.sector_id)) {
    throw new Error(`Invalid sector_id: ${String(raw.sector_id)}`)
  }
  if (typeof raw.theme !== 'string' || !Object.hasOwn(SECTOR_THEMES, raw.theme)) {
    throw new Error(`Unknown sector theme: ${String(raw.theme)}`)
  }
  const minSlots = allowEmpty ? 0 : 1
  if (!Array.isArray(raw.slots) || raw.slots.length < minSlots || raw.slots.length > 8) {
    throw new Error(`slots must be an array with ${minSlots} to 8 entries.`)
  }

  const seen = new Set()
  const slots = raw.slots.map(entry => {
    const clean = normalizeSlotEntry(entry, {allowFallbackArchetype})
    if (seen.has(clean.slot_index)) {
      throw new Error(`Duplicate slot_index: ${clean.slot_index}`)
    }
    seen.add(clean.slot_index)
    return clean
  })
  slots.sort((a, b) => a.slot_index - b.slot_index)
  return {
    sector_id: raw.sector_id,
    theme: raw.theme,
    slots,
  }
}

function defaultAnchors(count) {
  const anchors = []
  for (let i = 0; i < count; i++) {
    const angle = (i / count) * Math.PI * 2 - Math.PI / 2
    const x = Math.round(Math.cos(angle) * 4.5 * 100) / 100
    const z = Math.round(Math.sin(angle) * 4.0 * 100) / 100
    const yaw = Math.round((-angle - Math.PI / 2) * 100) / 100
    anchors.push({slot_index: i, x, y: 0, z, yaw})
  }
  return anchors
}

function clonePreset(sectorId) {
  const preset = Object.hasOwn(SECTOR_PRESETS, sectorId) ? SECTOR_PRESETS[sectorId] : SECTOR_PRESETS.living_hub
  return {
    sector_id: preset.sector_id,
    theme: preset.theme,
    slot_count: preset.slot_count,
    slots: preset.slots.map(s => ({...s})),
  }
}

function cloneSnapshot(state) {
  return {
    sector_id: state.sector_id,
    theme: state.theme,
    slot_count: state.slot_count,
    slots: state.slots.map(s => ({...s})),
  }
}

function readPersisted(storage, key) {
  if (!storage || typeof storage.getItem !== 'function') return null
  try {
    const raw = storage.getItem(key)
    if (!raw) return null
    const parsed = JSON.parse(raw)
    if (!parsed || typeof parsed !== 'object' || typeof parsed.activeSector !== 'string' || !parsed.sectors || typeof parsed.sectors !== 'object') {
      return null
    }
    const sectors = {}
    for (const [id, data] of Object.entries(parsed.sectors)) {
      if (!Object.hasOwn(SECTOR_PRESETS, id)) continue
      try {
        const clean = validateSectorLayout(data, {allowFallbackArchetype: true, allowEmpty: true})
        const maxSlots = SECTOR_PRESETS[id].slot_count
        if (clean.sector_id !== id || clean.slots.some(s => s.slot_index >= maxSlots)) continue
        sectors[id] = {
          sector_id: id,
          theme: clean.theme,
          slot_count: maxSlots,
          slots: clean.slots,
        }
      } catch {
        // Ignore corrupt single-sector entry and fall back to preset.
      }
    }
    const activeSector = Object.hasOwn(SECTOR_PRESETS, parsed.activeSector) ? parsed.activeSector : 'living_hub'
    return {activeSector, sectors}
  } catch {
    return null
  }
}

export function createSectorLayoutStore({
  initialSector = 'living_hub',
  storage = null,
  storageKey = 'troll-os-sector-layout-v1',
  maxUndo = 50,
  onChange = null,
} = {}) {
  const persisted = readPersisted(storage, storageKey)
  const sectors = new Map()
  for (const id of Object.keys(SECTOR_PRESETS)) {
    sectors.set(id, persisted?.sectors?.[id] ? cloneSnapshot(persisted.sectors[id]) : clonePreset(id))
  }
  let activeSector = persisted?.activeSector ?? (Object.hasOwn(SECTOR_PRESETS, initialSector) ? initialSector : 'living_hub')
  const undoStack = []

  function persist() {
    if (!storage || typeof storage.setItem !== 'function') return false
    try {
      const payload = {
        activeSector,
        sectors: Object.fromEntries([...sectors.entries()].map(([id, data]) => [id, cloneSnapshot(data)])),
      }
      storage.setItem(storageKey, JSON.stringify(payload))
      return true
    } catch {
      return false
    }
  }

  function current() {
    return sectors.get(activeSector)
  }

  function pushUndo() {
    undoStack.push({prevActiveSector: activeSector, targetSector: activeSector, snapshot: cloneSnapshot(current())})
    if (undoStack.length > maxUndo) undoStack.shift()
  }

  function anchorsFor(sectorId, slotCount) {
    if (Object.hasOwn(SECTOR_PRESETS, sectorId)) return SECTOR_PRESETS[sectorId].anchors.map(a => ({...a}))
    return defaultAnchors(slotCount)
  }

  function emitManifest() {
    const cur = current()
    return {
      sector_id: cur.sector_id,
      theme: cur.theme,
      slots: cur.slots.map(s => ({...s})),
    }
  }

  function getState() {
    const cur = current()
    return {
      sector_id: cur.sector_id,
      label: Object.hasOwn(SECTOR_PRESETS, cur.sector_id) ? SECTOR_PRESETS[cur.sector_id].label : cur.sector_id,
      theme: cur.theme,
      slot_count: cur.slot_count,
      slots: cur.slots.map(s => ({...s})),
      anchors: anchorsFor(cur.sector_id, cur.slot_count),
      canUndo: undoStack.length > 0,
      undoDepth: undoStack.length,
      presets: Object.values(SECTOR_PRESETS).map(p => ({sector_id: p.sector_id, label: p.label, slot_count: p.slot_count, theme: p.theme})),
      themes: Object.values(SECTOR_THEMES),
      tools: STARTER_TOOLS,
      archetypes: ARCHETYPE_REGISTRY,
    }
  }

  function notify() {
    persist()
    const st = getState()
    onChange?.(st)
    return st
  }

  function selectSector(sectorId) {
    if (typeof sectorId !== 'string' || !Object.hasOwn(SECTOR_PRESETS, sectorId)) {
      throw new Error(`Unknown sector_id: ${String(sectorId)}`)
    }
    if (sectorId === activeSector) return getState()
    activeSector = sectorId
    return notify()
  }

  function assignSlot(slotIndex, spec = {}) {
    const cur = current()
    if (!Number.isInteger(slotIndex) || slotIndex < 0 || slotIndex >= cur.slot_count) {
      throw new Error(`slot_index ${String(slotIndex)} is out of bounds for ${cur.sector_id} (0..${cur.slot_count - 1}).`)
    }
    const tool = typeof spec.tool_id === 'string' ? TOOL_MAP.get(spec.tool_id) : null
    const toolId = typeof spec.tool_id === 'string' ? spec.tool_id : 'omni_custom_tool'
    const archetypeId = resolveArchetypeId(spec.archetype_id ?? tool?.archetype_id)
    const accentColor = HEX_COLOR_RE.test(spec.accent_color ?? '')
      ? spec.accent_color.toUpperCase()
      : (tool?.accent_color ?? ARCHETYPE_MAP[archetypeId].defaultAccent)
    const customLabel = spec.custom_label !== undefined
      ? sanitizeLabel(spec.custom_label)
      : (tool?.display_name ?? ARCHETYPE_MAP[archetypeId].label)

    const nextSlot = normalizeSlotEntry({
      slot_index: slotIndex,
      tool_id: toolId,
      archetype_id: archetypeId,
      accent_color: accentColor,
      custom_label: customLabel,
    }, {allowFallbackArchetype: true})

    pushUndo()
    const idx = cur.slots.findIndex(s => s.slot_index === slotIndex)
    if (idx >= 0) cur.slots[idx] = nextSlot
    else cur.slots.push(nextSlot)
    cur.slots.sort((a, b) => a.slot_index - b.slot_index)
    return notify()
  }

  function clearSlot(slotIndex) {
    const cur = current()
    if (!Number.isInteger(slotIndex) || slotIndex < 0 || slotIndex >= cur.slot_count) {
      throw new Error(`slot_index ${String(slotIndex)} is out of bounds.`)
    }
    const idx = cur.slots.findIndex(s => s.slot_index === slotIndex)
    if (idx < 0) return getState()
    pushUndo()
    cur.slots.splice(idx, 1)
    return notify()
  }

  function swapSlots(indexA, indexB) {
    const cur = current()
    for (const idx of [indexA, indexB]) {
      if (!Number.isInteger(idx) || idx < 0 || idx >= cur.slot_count) {
        throw new Error(`slot_index ${String(idx)} is out of bounds.`)
      }
    }
    if (indexA === indexB) return getState()
    const posA = cur.slots.findIndex(s => s.slot_index === indexA)
    const posB = cur.slots.findIndex(s => s.slot_index === indexB)
    if (posA < 0 && posB < 0) return getState()
    pushUndo()
    if (posA >= 0 && posB >= 0) {
      const a = cur.slots[posA]
      const b = cur.slots[posB]
      cur.slots[posA] = {...b, slot_index: indexA}
      cur.slots[posB] = {...a, slot_index: indexB}
    } else if (posA >= 0) {
      cur.slots[posA] = {...cur.slots[posA], slot_index: indexB}
    } else {
      cur.slots[posB] = {...cur.slots[posB], slot_index: indexA}
    }
    cur.slots.sort((a, b) => a.slot_index - b.slot_index)
    return notify()
  }

  function setTheme(themeId) {
    if (typeof themeId !== 'string' || !Object.hasOwn(SECTOR_THEMES, themeId)) {
      throw new Error(`Unknown sector theme: ${String(themeId)}`)
    }
    const cur = current()
    if (cur.theme === themeId) return getState()
    pushUndo()
    cur.theme = themeId
    return notify()
  }

  function resetSector() {
    pushUndo()
    sectors.set(activeSector, clonePreset(activeSector))
    return notify()
  }

  function importManifest(raw) {
    const clean = validateSectorLayout(raw, {allowFallbackArchetype: true})
    if (!Object.hasOwn(SECTOR_PRESETS, clean.sector_id)) {
      throw new Error(`Unsupported sector_id for import: ${clean.sector_id}`)
    }
    const slotCount = SECTOR_PRESETS[clean.sector_id].slot_count
    if (clean.slots.some(s => s.slot_index >= slotCount)) {
      throw new Error(`Imported manifest exceeds slot count (${slotCount}) for ${clean.sector_id}.`)
    }
    const prevActive = activeSector
    const targetId = clean.sector_id
    const prevTargetSnap = cloneSnapshot(sectors.get(targetId))
    undoStack.push({prevActiveSector: prevActive, targetSector: targetId, snapshot: prevTargetSnap})
    if (undoStack.length > maxUndo) undoStack.shift()
    activeSector = targetId
    sectors.set(targetId, {
      sector_id: clean.sector_id,
      theme: clean.theme,
      slot_count: slotCount,
      slots: clean.slots,
    })
    return notify()
  }

  function undo() {
    const prev = undoStack.pop()
    if (!prev) return false
    activeSector = prev.prevActiveSector
    sectors.set(prev.targetSector, cloneSnapshot(prev.snapshot))
    persist()
    onChange?.(getState())
    return true
  }

  function bringToLife() {
    const cur = current()
    const manifest = validateSectorLayout({
      sector_id: cur.sector_id,
      theme: cur.theme,
      slots: cur.slots.length
        ? cur.slots
        : [{slot_index: 0, tool_id: 'omni_custom_tool', archetype_id: 'omni_terminal', accent_color: '#B388FF', custom_label: 'Trolley Hub'}],
    })
    const anchorMap = new Map(anchorsFor(cur.sector_id, cur.slot_count).map(a => [a.slot_index, a]))
    const anchors = manifest.slots.map(slot => ({
      ...slot,
      ...(anchorMap.get(slot.slot_index) ?? {x: 0, y: 0, z: 0, yaw: 0}),
      verb: ARCHETYPE_MAP[slot.archetype_id].verb,
    }))
    return {manifest, anchors}
  }

  return {
    selectSector,
    assignSlot,
    clearSlot,
    swapSlots,
    setTheme,
    resetSector,
    importManifest,
    undo,
    emitManifest,
    bringToLife,
    getState,
  }
}
