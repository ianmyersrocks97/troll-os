// Pure configuration map for the 13-zone, 5-strata + central-spine World Tree environment.
// Zero Three.js dependency so Node unit tests and UI panels can share the single source of truth.

export const STRATA = Object.freeze([
  Object.freeze({id: 'canopy', elevation: 4, label: 'Canopy (Crown)', yLabel: 'Y = +4'}),
  Object.freeze({id: 'upper', elevation: 3, label: 'Upper Branches', yLabel: 'Y = +3'}),
  Object.freeze({id: 'mid_upper', elevation: 2, label: 'Mid-Upper Branches', yLabel: 'Y = +2'}),
  Object.freeze({id: 'mid_lower', elevation: 1, label: 'Mid-Lower Branches', yLabel: 'Y = +1'}),
  Object.freeze({id: 'ground', elevation: 0, label: 'Ground & Shore', yLabel: 'Y = 0'}),
  Object.freeze({id: 'roots', elevation: -1, label: 'The Roots (Subterranean)', yLabel: 'Y = -1'}),
  Object.freeze({id: 'spine', elevation: 2, label: 'Central Spine', yLabel: 'Y = -1 to +4'}),
])

export const OVERVIEW_CAMERA = Object.freeze({
  target: Object.freeze([0, 8.6, 0]),
  yaw: 0.04,
  pitch: 0.03,
  far: 42,
})

/** The branch where each area Troll OS improves by itself belongs. The stage itself always comes from the Coordinator. */
export const STAGE_BRANCH = Object.freeze({jobs: 'kernel', router: 'hive_ai', scout: 'hive_ai', code: 'terminal'})
const STAGES = ['Watch', 'Suggest', 'Try', 'Keep']
/** [{title, stage}] of one branch. Anything unknown or malformed shows nothing. */
export function stagesOf(zoneId, stages) {
  return (Array.isArray(stages) ? stages : []).filter(s => Object.hasOwn(STAGE_BRANCH, s?.area ?? '') && STAGE_BRANCH[s.area] === zoneId && STAGES.includes(s.stage) && typeof s.title === 'string')
}

function freezeZone(z) {
  return Object.freeze({
    ...z,
    pos: Object.freeze([...z.pos]),
    gods: Object.freeze([...z.gods]),
    spans: z.spans ? Object.freeze([...z.spans]) : null,
    cameraFocus: Object.freeze({
      ...z.cameraFocus,
      target: Object.freeze([...z.cameraFocus.target]),
    }),
    lighting: Object.freeze({...z.lighting}),
    hook: Object.freeze({...z.hook}),
    diorama: Object.freeze({...z.diorama}),
  })
}

export const ZONES = Object.freeze([
  freezeZone({
    id: 'hive_ai',
    name: 'Hive AI',
    subtitle: 'Central Orchestrator',
    osFunction: 'Global AI assistant, task routing, multi-agent command center.',
    stratum: 4,
    tier: 'canopy',
    pos: [0, 20.6, 0],
    radius: 3.8,
    gods: ['genie', 'zeus', 'prometheus'],
    primaryGod: 'genie',
    defaultScene: 4,
    cameraFocus: {target: [0, 22.0, 0], yaw: 0.05, pitch: 0.1, far: 11.4},
    lighting: {arcane: '#8cf4ff', steampunk: '#ffd480'},
    hook: {id: 'command_palette', label: 'Pulse Orchestrator', action: 'pulse_crown'},
    entranceId: 'crown_aperture',
    entranceName: 'The Crown Aperture',
    shellStyle: 'crown_dais',
    culture: 'Arabian / Ancient Greek',
    diorama: {radius: 3.05, height: 1.9, offset: [0, 1.55, -0.55]},
  }),
  freezeZone({
    id: 'file_system',
    name: 'File System',
    subtitle: 'Directory Storage',
    osFunction: 'Core file explorer, directory tree navigation, vertical travel hub.',
    stratum: 2,
    tier: 'spine',
    spans: [-1, 4],
    pos: [0, 9.6, 1.5],
    radius: 2.6,
    gods: ['poseidon'],
    primaryGod: 'poseidon',
    defaultScene: 4,
    cameraFocus: {target: [0, 9.8, 1.2], yaw: 0.06, pitch: 0.06, far: 12.2},
    lighting: {arcane: '#ffbe73', steampunk: '#e6a855'},
    hook: {id: 'directory_explorer', label: 'Cycle Trunk Lift', action: 'cycle_lift'},
    entranceId: 'tide_lock_shaft',
    entranceName: 'The Tide-Lock Shaft',
    shellStyle: 'cutaway_shaft',
    culture: 'Aegean Maritime',
    diorama: {radius: 1.45, height: 1.38, offset: [0, 1.32, 0.35]},
  }),
  freezeZone({
    id: 'creative',
    name: 'Creative',
    subtitle: 'Design & Art Suite',
    osFunction: 'Image generation, canvas editor, 3D/2D asset studio.',
    stratum: 3,
    tier: 'upper',
    pos: [-10.4, 16.0, 1.5],
    radius: 3.3,
    gods: ['golem', 'daedalus', 'loki'],
    primaryGod: 'golem',
    defaultScene: 9,
    cameraFocus: {target: [-10.4, 17.2, 1.5], yaw: -0.22, pitch: 0.12, far: 9.8},
    lighting: {arcane: '#ffd58c', steampunk: '#ffbe76'},
    hook: {id: 'studio_canvas', label: 'Next Canvas Art', action: 'cycle_canvas'},
    entranceId: 'sunbeam_portico',
    entranceName: 'The Sunbeam Portico',
    shellStyle: 'studio_terrace',
    culture: 'Prague / Minoan / Norse',
    diorama: {radius: 2.65, height: 1.75, offset: [0, 1.48, -0.35]},
  }),
  freezeZone({
    id: 'browser',
    name: 'Browser',
    subtitle: 'Navigation & Maps',
    osFunction: 'Web browser, knowledge graph, external search & bookmarks.',
    stratum: 3,
    tier: 'upper',
    pos: [10.4, 16.0, 1.5],
    radius: 3.3,
    gods: ['merlin', 'thoth'],
    primaryGod: 'merlin',
    defaultScene: 7,
    cameraFocus: {target: [10.4, 17.2, 1.5], yaw: 0.22, pitch: 0.12, far: 9.8},
    lighting: {arcane: '#a9b8ff', steampunk: '#d9b978'},
    hook: {id: 'armillary_nav', label: 'Spin Armillary', action: 'spin_armillary'},
    entranceId: 'waystone_arch',
    entranceName: 'The Waystone Arch',
    shellStyle: 'observatory_deck',
    culture: 'Arthurian / Egyptian',
    diorama: {radius: 2.65, height: 1.75, offset: [0, 1.48, -0.35]},
  }),
  freezeZone({
    id: 'notes',
    name: 'Notes & Documents',
    subtitle: 'Archives',
    osFunction: 'Markdown notes, wiki, long-form documents, knowledge base.',
    stratum: 2,
    tier: 'mid_upper',
    pos: [-11.4, 11.4, 2.0],
    radius: 3.4,
    gods: ['brigid', 'ganesh'],
    primaryGod: 'brigid',
    defaultScene: 4,
    cameraFocus: {target: [-11.4, 12.5, 2.0], yaw: -0.25, pitch: 0.1, far: 9.8},
    lighting: {arcane: '#ffb15c', steampunk: '#e69f52'},
    hook: {id: 'archive_reader', label: 'Send Pneumatic Tube', action: 'pulse_archive'},
    entranceId: 'owl_lintel',
    entranceName: 'The Owl-Lintel Threshold',
    shellStyle: 'curved_library',
    culture: 'Celtic / Hindu',
    diorama: {radius: 2.75, height: 1.75, offset: [0, 1.48, -0.35]},
  }),
  freezeZone({
    id: 'telemetry',
    name: 'System Telemetry',
    subtitle: 'Performance',
    osFunction: 'CPU/GPU/memory monitoring, agent logs, system health.',
    stratum: 2,
    tier: 'mid_upper',
    pos: [11.4, 11.4, 2.0],
    radius: 3.4,
    gods: ['atlas', 'hera'],
    primaryGod: 'atlas',
    defaultScene: 4,
    cameraFocus: {target: [11.4, 12.5, 2.0], yaw: 0.25, pitch: 0.1, far: 9.8},
    lighting: {arcane: '#7ec8ff', steampunk: '#ff954a'},
    hook: {id: 'telemetry_console', label: 'Vent Steam / Surge', action: 'surge_telemetry'},
    entranceId: 'storm_breaker_airlock',
    entranceName: 'The Storm-Breaker Airlock',
    shellStyle: 'industrial_boiler',
    culture: 'Greek Titan / Royal',
    diorama: {radius: 2.75, height: 1.75, offset: [0, 1.48, -0.35]},
  }),
  freezeZone({
    id: 'security',
    name: 'Security',
    subtitle: 'Encryption Vault',
    osFunction: 'Key management, authentication, permissions, encrypted storage.',
    stratum: 1,
    tier: 'mid_lower',
    pos: [-10.8, 6.6, 1.8],
    radius: 3.3,
    gods: ['cerberus', 'anubis'],
    primaryGod: 'cerberus',
    defaultScene: 5,
    cameraFocus: {target: [-10.8, 7.8, 1.8], yaw: -0.22, pitch: 0.1, far: 9.8},
    lighting: {arcane: '#8fe6ff', steampunk: '#8ca6bf'},
    hook: {id: 'vault_toggle', label: 'Toggle Vault Seal', action: 'toggle_vault'},
    entranceId: 'bifrost_drawbridge',
    entranceName: 'The Bifrost Drawbridge',
    shellStyle: 'fortress_bastion',
    culture: 'Underworld / Egyptian',
    diorama: {radius: 2.65, height: 1.75, offset: [0, 1.48, -0.35]},
  }),
  freezeZone({
    id: 'arcade',
    name: 'Arcade',
    subtitle: 'Mini-Games',
    osFunction: 'Interactive simulations, mini-games, sandbox experiments.',
    stratum: 1,
    tier: 'mid_lower',
    pos: [10.8, 6.6, 1.8],
    radius: 3.3,
    gods: ['pele', 'athena'],
    primaryGod: 'pele',
    defaultScene: 4,
    cameraFocus: {target: [10.8, 7.8, 1.8], yaw: 0.22, pitch: 0.1, far: 9.8},
    lighting: {arcane: '#ffd080', steampunk: '#ff8a66'},
    hook: {id: 'arcade_sandbox', label: 'Roll Dice / Spin Wheel', action: 'spin_arcade'},
    entranceId: 'triumphal_marquee',
    entranceName: 'The Triumphal Marquee',
    shellStyle: 'colosseum_carnival',
    culture: 'Polynesian / Greek',
    diorama: {radius: 2.65, height: 1.75, offset: [0, 1.48, -0.35]},
  }),
  freezeZone({
    id: 'sound',
    name: 'Sound & Audio',
    subtitle: 'Media Player',
    osFunction: 'Music player, ambient soundscapes, voice/SFX mixer.',
    stratum: 0,
    tier: 'ground',
    pos: [-10.2, 1.5, 2.4],
    radius: 3.6,
    gods: ['apollo'],
    primaryGod: 'apollo',
    defaultScene: 4,
    cameraFocus: {target: [-10.2, 2.8, 2.4], yaw: -0.2, pitch: 0.12, far: 10.2},
    lighting: {arcane: '#7ff0d4', steampunk: '#e6b86a'},
    hook: {id: 'audio_visualizer', label: 'Chime Bells & Harp', action: 'chime_sound'},
    entranceId: 'acoustic_shell',
    entranceName: 'The Acoustic Shell',
    shellStyle: 'amphitheater_falls',
    culture: 'Ancient Greek',
    diorama: {radius: 2.85, height: 1.82, offset: [0, 1.55, -0.35]},
  }),
  freezeZone({
    id: 'comms',
    name: 'Communications',
    subtitle: 'Networks & Mail',
    osFunction: 'Messaging, email, webhooks, multiplayer/network status.',
    stratum: 0,
    tier: 'ground',
    pos: [10.2, 1.5, 2.4],
    radius: 3.6,
    gods: ['hermes', 'iris'],
    primaryGod: 'hermes',
    defaultScene: 10,
    cameraFocus: {target: [10.2, 2.8, 2.4], yaw: 0.2, pitch: 0.12, far: 10.2},
    lighting: {arcane: '#ffe199', steampunk: '#f0b86e'},
    hook: {id: 'dispatch_signal', label: 'Flash Lighthouse', action: 'flash_lighthouse'},
    entranceId: 'harbor_pier_gate',
    entranceName: 'The Harbor Pier Gate',
    shellStyle: 'harbor_pier',
    culture: 'Mediterranean Maritime',
    diorama: {radius: 2.85, height: 1.82, offset: [0, 1.55, -0.35]},
  }),
  freezeZone({
    id: 'backup',
    name: 'Backup',
    subtitle: 'Version Control & History',
    osFunction: 'Git history, snapshots, rollbacks, cold storage.',
    stratum: -1,
    tier: 'roots',
    pos: [-8.8, -3.6, 1.6],
    radius: 3.2,
    gods: ['odin'],
    primaryGod: 'odin',
    defaultScene: 6,
    cameraFocus: {target: [-8.8, -2.5, 1.6], yaw: -0.18, pitch: 0.08, far: 9.6},
    lighting: {arcane: '#9db8e0', steampunk: '#b0a695'},
    hook: {id: 'snapshot_scrub', label: 'Flip Hourglass', action: 'pulse_backup'},
    entranceId: 'catacomb_seal',
    entranceName: 'The Catacomb Seal',
    shellStyle: 'catacomb_vault',
    culture: 'Norse Vault Catacomb',
    diorama: {radius: 2.55, height: 1.72, offset: [0, 1.48, -0.25]},
  }),
  freezeZone({
    id: 'kernel',
    name: 'Kernel',
    subtitle: 'Hardware Drivers',
    osFunction: 'Core engine settings, plugins, hardware/API drivers, system power.',
    stratum: -1,
    tier: 'roots',
    pos: [0, -3.8, 1.2],
    radius: 3.4,
    gods: ['gaia'],
    primaryGod: 'gaia',
    defaultScene: 5,
    cameraFocus: {target: [0, -2.5, 1.2], yaw: 0.04, pitch: 0.08, far: 9.8},
    lighting: {arcane: '#6ef2ff', steampunk: '#ff8833'},
    hook: {id: 'driver_conduits', label: 'Energize Root Veins', action: 'pulse_kernel'},
    entranceId: 'root_heart_iris',
    entranceName: 'The Root-Heart Iris',
    shellStyle: 'root_cavern',
    culture: 'Primordial Earth Shrine',
    diorama: {radius: 2.65, height: 1.75, offset: [0, 1.48, -0.3]},
  }),
  freezeZone({
    id: 'terminal',
    name: 'Terminal',
    subtitle: 'Code Forge & Compiler',
    osFunction: 'CLI, code execution, build scripts, compiler output.',
    stratum: -1,
    tier: 'roots',
    pos: [8.8, -3.6, 1.6],
    radius: 3.2,
    gods: ['hephaestus', 'sun_wukong'],
    primaryGod: 'hephaestus',
    defaultScene: 3,
    cameraFocus: {target: [8.8, -2.5, 1.6], yaw: 0.18, pitch: 0.08, far: 9.6},
    lighting: {arcane: '#ff6e2b', steampunk: '#ff7f33'},
    hook: {id: 'forge_compile', label: 'Strike Forge Anvil', action: 'strike_forge'},
    entranceId: 'bellows_gate',
    entranceName: 'The Bellows Gate',
    shellStyle: 'volcanic_foundry',
    culture: 'Greek Foundry / Chinese Alchemy',
    diorama: {radius: 2.55, height: 1.72, offset: [0, 1.48, -0.25]},
  }),
])

export const ZONE_ORDER = Object.freeze(ZONES.map(z => z.id))
export const ZONE_BY_ID = Object.freeze(Object.fromEntries(ZONES.map(z => [z.id, z])))

export const CONNECTIONS = Object.freeze([
  Object.freeze({id: 'term_kernel', from: 'terminal', to: 'kernel', kind: 'molten', label: 'Molten compiled energy → Kernel'}),
  Object.freeze({id: 'kernel_telemetry', from: 'kernel', to: 'telemetry', kind: 'energy', label: 'Core power conduit → Telemetry'}),
  Object.freeze({id: 'telemetry_hive', from: 'telemetry', to: 'hive_ai', kind: 'energy', label: 'Telemetry conduit → Hive AI'}),
  Object.freeze({id: 'kernel_fs', from: 'kernel', to: 'file_system', kind: 'energy', label: 'Taproot bus → File System'}),
  Object.freeze({id: 'fs_hive', from: 'file_system', to: 'hive_ai', kind: 'neural', label: 'Central trunk lift → Hive AI'}),
  Object.freeze({id: 'fs_notes', from: 'file_system', to: 'notes', kind: 'pneumatic', label: 'Filing tubes ↔ Archives'}),
  Object.freeze({id: 'fs_creative', from: 'file_system', to: 'creative', kind: 'pneumatic', label: 'Asset dumbwaiter ↔ Creative'}),
  Object.freeze({id: 'fs_backup', from: 'file_system', to: 'backup', kind: 'pneumatic', label: 'Snapshot chute ↔ Backup'}),
  Object.freeze({id: 'security_kernel', from: 'security', to: 'kernel', kind: 'ward', label: 'Encryption seal ↔ Kernel'}),
  Object.freeze({id: 'security_comms', from: 'security', to: 'comms', kind: 'ward', label: 'Perimeter ward ↔ Harbor'}),
  Object.freeze({id: 'hive_creative', from: 'hive_ai', to: 'creative', kind: 'neural', label: 'Orchestrator beam → Creative'}),
  Object.freeze({id: 'hive_browser', from: 'hive_ai', to: 'browser', kind: 'neural', label: 'Orchestrator beam → Browser'}),
  Object.freeze({id: 'fs_arcade', from: 'file_system', to: 'arcade', kind: 'bridge', label: 'Branch catwalk → Arcade'}),
  Object.freeze({id: 'fs_sound', from: 'file_system', to: 'sound', kind: 'bridge', label: 'Stone stairway → Sound'}),
  Object.freeze({id: 'fs_comms', from: 'file_system', to: 'comms', kind: 'bridge', label: 'Harbor causeway → Comms'}),
])

export const GOD_TO_ZONE = Object.freeze(
  Object.fromEntries(ZONES.flatMap(z => z.gods.map(g => [g, z.id]))),
)

export function getZoneForGod(godId) {
  return ZONE_BY_ID[GOD_TO_ZONE[godId]] ?? null
}

export function getConnectionsForZone(zoneId) {
  return CONNECTIONS.filter(c => c.from === zoneId || c.to === zoneId)
}

/** Deterministic non-overlapping seat offset [x, y, z] relative to a zone platform's origin. */
export function seatOffsetForGod(godId) {
  const zone = getZoneForGod(godId)
  if (!zone) return [0, 0.26, 1.05]
  const idx = zone.gods.indexOf(godId)
  const n = zone.gods.length
  if (zone.id === 'hive_ai') {
    const offsets = [[-1.55, 0.34, 1.35], [0, 0.34, 1.85], [1.55, 0.34, 1.35]]
    return offsets[idx] ?? [0, 0.34, 1.65]
  }
  if (zone.id === 'file_system') {
    return [0, 0.28, 1.38]
  }
  if (n === 1) return [0, 0.26, 1.18]
  if (n === 2) return [idx === 0 ? -1.12 : 1.12, 0.26, 1.16]
  if (n === 3) {
    const offsets = [[-1.32, 0.26, 0.96], [0, 0.26, 1.48], [1.32, 0.26, 0.96]]
    return offsets[idx] ?? [0, 0.26, 1.2]
  }
  const a = -Math.PI * 0.7 + (idx / Math.max(1, n - 1)) * Math.PI * 0.4
  return [Math.cos(a) * 1.3, 0.26, 1.1 + Math.sin(a) * 0.45]
}

/** World-space seat position [x, y, z] for any Pantheon god. */
export function seatPositionForGod(godId) {
  const zone = getZoneForGod(godId)
  if (!zone) return [0, 2, 0]
  const [ox, oy, oz] = seatOffsetForGod(godId)
  return [zone.pos[0] + ox, zone.pos[1] + oy, zone.pos[2] + oz]
}

/**
 * Pure structural validator: asserts 13 zones, exact 1:1 coverage of all gods in `godsList`,
 * valid connection endpoints, and sane strata elevations.
 */
export function validateWorldTreeConfig(godsList) {
  const errors = []
  if (ZONES.length !== 13) errors.push(`expected 13 zones, got ${ZONES.length}`)
  const ids = new Set()
  const mappedGods = new Map()
  for (const z of ZONES) {
    if (ids.has(z.id)) errors.push(`duplicate zone id: ${z.id}`)
    ids.add(z.id)
    if (!Number.isInteger(z.stratum) || z.stratum < -1 || z.stratum > 4) {
      errors.push(`invalid stratum ${z.stratum} on zone ${z.id}`)
    }
    if (!z.gods.includes(z.primaryGod)) {
      errors.push(`primaryGod ${z.primaryGod} not listed in zone ${z.id}.gods`)
    }
    for (const g of z.gods) {
      if (mappedGods.has(g)) errors.push(`duplicate god mapping: ${g} in ${mappedGods.get(g)} and ${z.id}`)
      mappedGods.set(g, z.id)
    }
  }
  if (Array.isArray(godsList)) {
    const expected = new Set(godsList)
    for (const g of expected) {
      if (!mappedGods.has(g)) errors.push(`unmapped god: ${g}`)
    }
    for (const g of mappedGods.keys()) {
      if (!expected.has(g)) errors.push(`unknown god in zones: ${g}`)
    }
  }
  for (const c of CONNECTIONS) {
    if (!ids.has(c.from)) errors.push(`connection ${c.id}: unknown from ${c.from}`)
    if (!ids.has(c.to)) errors.push(`connection ${c.id}: unknown to ${c.to}`)
  }
  return {ok: errors.length === 0, errors}
}
