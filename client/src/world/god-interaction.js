// Pure 4-state God-to-Environment interaction FSM and canonical 24-god profile catalog.
// Zero Three.js dependency so Node tests, Level 0 World Tree, and Level 1 Realms share one contract.

export const INTERACTION_STATES = Object.freeze(['IDLE', 'TELEMETRY_ACTIVE', 'USER_FOCUS', 'HANDOFF'])

function freezeProfile(p) {
  return Object.freeze({...p})
}

export const GOD_PROFILES = Object.freeze({
  genie: freezeProfile({
    id: 'genie',
    zoneId: 'hive_ai',
    culture: 'Arabian / Geometric',
    roomName: 'Crown Aperture Sanctum',
    entranceId: 'crown_aperture',
    entranceName: 'The Crown Aperture',
    primaryProp: 'Girih star-tile routing ring',
    secondaryProp: 'Floating brass astrolabe lanterns',
    idleCue: 'Orbits the dais and aligns star tiles',
    telemetryCue: 'Illuminates active sub-agent routes across girih tiles',
    focusCue: 'Sweeps hand outward toward the crown orb',
    handoffCue: 'Projects an iris pulse down the trunk spine',
  }),
  zeus: freezeProfile({
    id: 'zeus',
    zoneId: 'hive_ai',
    culture: 'Ancient Greek',
    roomName: 'Olympian Command Dais',
    entranceId: 'crown_aperture',
    entranceName: 'The Crown Aperture',
    primaryProp: 'Doric conduit pillar & keraunos ring',
    secondaryProp: 'Storm-brass thunder standards',
    idleCue: 'Surveys the upper canopy conduits',
    telemetryCue: 'Charges conduit ring during swarm-herding spikes',
    focusCue: 'Levels staff toward the active branch',
    handoffCue: 'Strikes conduit node to wake target zone',
  }),
  prometheus: freezeProfile({
    id: 'prometheus',
    zoneId: 'hive_ai',
    culture: 'Ancient Greek',
    roomName: 'Eternal Brazier Terrace',
    entranceId: 'crown_aperture',
    entranceName: 'The Crown Aperture',
    primaryProp: 'Eternal bronze ember brazier',
    secondaryProp: 'Titan prompt-scroll racks',
    idleCue: 'Tends the steady crown ember',
    telemetryCue: 'Flares brazier as new tasks spin up',
    focusCue: 'Lifts a warm ember toward the visitor',
    handoffCue: 'Casts an ignition spark into the central orb',
  }),
  poseidon: freezeProfile({
    id: 'poseidon',
    zoneId: 'file_system',
    culture: 'Aegean Maritime',
    roomName: 'Tide-Lock Shaft',
    entranceId: 'tide_lock_shaft',
    entranceName: 'The Tide-Lock Shaft',
    primaryProp: 'Trident-spoked bulkhead wheel',
    secondaryProp: 'Indexed aquatic pneumatic tubes',
    idleCue: 'Monitors tide-lock pressure gauges',
    telemetryCue: 'Cycles pneumatic capsules through the shaft',
    focusCue: 'Turns the bulkhead wheel to greet the visitor',
    handoffCue: 'Strikes the base to ripple a transfer pulse up-spine',
  }),
  hephaestus: freezeProfile({
    id: 'hephaestus',
    zoneId: 'terminal',
    culture: 'Ancient Greek Foundry',
    roomName: 'Volcanic Smithy Forge',
    entranceId: 'bellows_gate',
    entranceName: 'The Bellows Gate',
    primaryProp: 'Iron anvil & quench trough',
    secondaryProp: 'Black-figure foundry crucibles',
    idleCue: 'Heats ingots beside the furnace hearth',
    telemetryCue: 'Strikes anvil in rhythm with active build steps',
    focusCue: 'Rests hammer on anvil and turns to acknowledge',
    handoffCue: 'Sends a molten ingot pulse toward Kernel',
  }),
  sun_wukong: freezeProfile({
    id: 'sun_wukong',
    zoneId: 'terminal',
    culture: 'Chinese Taoist Alchemy',
    roomName: 'Alchemy Furnace Chamber',
    entranceId: 'bellows_gate',
    entranceName: 'The Bellows Gate',
    primaryProp: 'Extensible Ruyi Jingu Bang pillar',
    secondaryProp: 'Taoist cauldron & fulu talisman rack',
    idleCue: 'Balances the golden-banded staff',
    telemetryCue: 'Scales Ruyi staff height with real memory load',
    focusCue: 'Twirls talisman sleeve toward the visitor',
    handoffCue: 'Flicks a burning fulu spark into the root conduit',
  }),
  golem: freezeProfile({
    id: 'golem',
    zoneId: 'creative',
    culture: 'Prague Clay Guild',
    roomName: 'Sculptor Clay Atelier',
    entranceId: 'sunbeam_portico',
    entranceName: 'The Sunbeam Portico',
    primaryProp: 'Revolving potter wheel & calipers',
    secondaryProp: 'Carved stone plinth maquettes',
    idleCue: 'Smooths wet clay forms on the turntable',
    telemetryCue: 'Rotates sculpting plinth during asset bakes',
    focusCue: 'Raises caliper frame toward the visitor',
    handoffCue: 'Slides finished maquette onto the dumbwaiter',
  }),
  daedalus: freezeProfile({
    id: 'daedalus',
    zoneId: 'creative',
    culture: 'Minoan / Cretan Workshop',
    roomName: 'Labyrinth Drafting Studio',
    entranceId: 'sunbeam_portico',
    entranceName: 'The Sunbeam Portico',
    primaryProp: 'Blueprint drafting table & winged jig',
    secondaryProp: 'Mini brass labyrinth orrery',
    idleCue: 'Inks wing rib schematics',
    telemetryCue: 'Rotates gear templates and drafts projections',
    focusCue: 'Presents compass frame to the camera',
    handoffCue: 'Dispatches schematic tube toward File System',
  }),
  loki: freezeProfile({
    id: 'loki',
    zoneId: 'creative',
    culture: 'Norse Illusion Theater',
    roomName: 'Prism Splice Stage',
    entranceId: 'sunbeam_portico',
    entranceName: 'The Sunbeam Portico',
    primaryProp: 'Rotating prism mirror lectern',
    secondaryProp: 'Stage splice frames & director lenses',
    idleCue: 'Refracts stage shards through twin prisms',
    telemetryCue: 'Cycles shard planes during media edits',
    focusCue: 'Angles central prism to catch the gaze',
    handoffCue: 'Flashes a spliced light beam toward Hive AI',
  }),
  merlin: freezeProfile({
    id: 'merlin',
    zoneId: 'browser',
    culture: 'Arthurian Celestial',
    roomName: 'Starlight Armillary Observatory',
    entranceId: 'waystone_arch',
    entranceName: 'The Waystone Arch',
    primaryProp: 'Geared brass armillary & crystal staff',
    secondaryProp: 'Illuminated star-chart lectern',
    idleCue: 'Tracks slow planetary alignments',
    telemetryCue: 'Spins gimbal rings as charts update',
    focusCue: 'Points crystal tip toward the observer',
    handoffCue: 'Beams a celestial bearing to Hive AI',
  }),
  thoth: freezeProfile({
    id: 'thoth',
    zoneId: 'browser',
    culture: 'Ancient Egyptian',
    roomName: 'Moonlit Cartography Deck',
    entranceId: 'waystone_arch',
    entranceName: 'The Waystone Arch',
    primaryProp: 'Papyrus star-globe & reed stylus',
    secondaryProp: 'Lunar pylon citation obelisks',
    idleCue: 'Inscribes star coordinates on papyrus',
    telemetryCue: 'Elevates globe rings on live lookups',
    focusCue: 'Offers illuminated scroll toward camera',
    handoffCue: 'Traces a citation ray to Notes & Documents',
  }),
  apollo: freezeProfile({
    id: 'apollo',
    zoneId: 'sound',
    culture: 'Ancient Greek',
    roomName: 'Acoustic Amphitheater',
    entranceId: 'acoustic_shell',
    entranceName: 'The Acoustic Shell',
    primaryProp: 'Giant golden concert harp & organ keys',
    secondaryProp: 'Hanging bronze resonance bells',
    idleCue: 'Resonates soft harmonic overtones',
    telemetryCue: 'Vibrates harp strings and swings bells on activity',
    focusCue: 'Bows across the proscenium arch',
    handoffCue: 'Sends a resonant chord ripple up the trunk',
  }),
  brigid: freezeProfile({
    id: 'brigid',
    zoneId: 'notes',
    culture: 'Celtic Scriptorium',
    roomName: 'Autumn Scriptorium Gallery',
    entranceId: 'owl_lintel',
    entranceName: 'The Owl-Lintel Threshold',
    primaryProp: 'Curved reading lectern & hearth quill',
    secondaryProp: 'Illuminated manuscript shelves',
    idleCue: 'Tends the warm reading desk lamp',
    telemetryCue: 'Turns bound folio pages as notes index',
    focusCue: 'Opens folio toward the visitor',
    handoffCue: 'Sends parchment capsule along pneumatic tube',
  }),
  ganesh: freezeProfile({
    id: 'ganesh',
    zoneId: 'notes',
    culture: 'Hindu Counting Sanctuary',
    roomName: 'Ledger & Lotus Archive',
    entranceId: 'owl_lintel',
    entranceName: 'The Owl-Lintel Threshold',
    primaryProp: 'Carved brass abacus & lotus lectern',
    secondaryProp: 'Scroll-cubby ledger cabinets',
    idleCue: 'Slides wooden ledger beads evenly',
    telemetryCue: 'Cycles abacus rows on archive jobs',
    focusCue: 'Inclines ledger tray toward the camera',
    handoffCue: 'Routes verified ledger slip to File System',
  }),
  atlas: freezeProfile({
    id: 'atlas',
    zoneId: 'telemetry',
    culture: 'Greek Titan Foundry',
    roomName: 'Titan Load Deck',
    entranceId: 'storm_breaker_airlock',
    entranceName: 'The Storm-Breaker Airlock',
    primaryProp: 'Spoked load flywheel & null-honest dials',
    secondaryProp: 'Twin copper ballast boilers',
    idleCue: 'Steadies the bronze horizon frame',
    telemetryCue: 'Shows real finite GPU/VRAM/temp angles only',
    focusCue: 'Taps horizon dial frame toward camera',
    handoffCue: 'Vents pressure pulse up to Hive AI',
  }),
  hera: freezeProfile({
    id: 'hera',
    zoneId: 'telemetry',
    culture: 'Ancient Greek Royal',
    roomName: 'Peacock Vigil Gallery',
    entranceId: 'storm_breaker_airlock',
    entranceName: 'The Storm-Breaker Airlock',
    primaryProp: 'Vigil mirror & diadem status ring',
    secondaryProp: 'Peacock-eye watch pedestals',
    idleCue: 'Scans calm watch horizons',
    telemetryCue: 'Highlights vigil rings on active jobs',
    focusCue: 'Turns gilded mirror toward visitor',
    handoffCue: 'Signals session continuity arc to Crown',
  }),
  cerberus: freezeProfile({
    id: 'cerberus',
    zoneId: 'security',
    culture: 'Underworld Bastion',
    roomName: 'Iron-Ward Gatehouse',
    entranceId: 'bifrost_drawbridge',
    entranceName: 'The Bifrost Drawbridge',
    primaryProp: 'Spoked vault wheel & rune lock-slot',
    secondaryProp: 'Hexagonal perimeter ward pylons',
    idleCue: 'Guards the sealed circular vault door',
    telemetryCue: 'Pulses perimeter ward hexagons on checks',
    focusCue: 'Sets vigilant gaze onto the drawbridge',
    handoffCue: 'Dispatches ward seal toward Kernel and Comms',
  }),
  anubis: freezeProfile({
    id: 'anubis',
    zoneId: 'security',
    culture: 'Ancient Egyptian',
    roomName: 'Hall of Measured Proof',
    entranceId: 'catacomb_seal',
    entranceName: 'The Catacomb Seal',
    primaryProp: 'Golden Scale of Ma’at & proof feather',
    secondaryProp: 'Twin jackal brazier obelisks',
    idleCue: 'Balances the scales evenly',
    telemetryCue: 'Tips scales as evaluation checks run',
    focusCue: 'Presents upright scale beam to visitor',
    handoffCue: 'Seals proof pulse toward Backup vaults',
  }),
  pele: freezeProfile({
    id: 'pele',
    zoneId: 'arcade',
    culture: 'Polynesian / Volcanic',
    roomName: 'Caldera Arena Plaza',
    entranceId: 'triumphal_marquee',
    entranceName: 'The Triumphal Marquee',
    primaryProp: 'Volcanic sand-table & obsidian dice',
    secondaryProp: 'Tiki torch marquee markers',
    idleCue: 'Warms volcanic sandbox stones',
    telemetryCue: 'Spins carved dice across the inlaid board',
    focusCue: 'Raises glowing shard over the board',
    handoffCue: 'Sends arcade launch arc toward File System',
  }),
  athena: freezeProfile({
    id: 'athena',
    zoneId: 'arcade',
    culture: 'Ancient Greek Strategic',
    roomName: 'Athenian Strategy Colosseum',
    entranceId: 'triumphal_marquee',
    entranceName: 'The Triumphal Marquee',
    primaryProp: 'Golden workflow loom & strategy table',
    secondaryProp: 'Marble owl-crest banner plinths',
    idleCue: 'Aligns golden thread nodes across the loom',
    telemetryCue: 'Weaves live branch lines on active routines',
    focusCue: 'Acknowledges visitor from the loom dais',
    handoffCue: 'Casts strategic pulse toward Notes & Hive AI',
  }),
  hermes: freezeProfile({
    id: 'hermes',
    zoneId: 'comms',
    culture: 'Mediterranean Maritime',
    roomName: 'Beacon Pier & Telegraph',
    entranceId: 'harbor_pier_gate',
    entranceName: 'The Harbor Pier Gate',
    primaryProp: 'Rotating Fresnel lighthouse & bell cord',
    secondaryProp: 'Telegraph mast & winged caduceus post',
    idleCue: 'Sweeps the harbor beacon steadily',
    telemetryCue: 'Rings bell & speeds beacon on active dispatches',
    focusCue: 'Tips winged cap at the pier gate',
    handoffCue: 'Releases dispatch pulse toward Security & Spine',
  }),
  iris: freezeProfile({
    id: 'iris',
    zoneId: 'comms',
    culture: 'Greek Harbor Sky-Bridge',
    roomName: 'Lantern & Dove Quay',
    entranceId: 'harbor_pier_gate',
    entranceName: 'The Harbor Pier Gate',
    primaryProp: 'Signal-flag davit & lantern reel',
    secondaryProp: 'Dovecote arches & mooring bollards',
    idleCue: 'Tends moored harbor signal lanterns',
    telemetryCue: 'Lifts glowing lanterns during active messages',
    focusCue: 'Parts prism flags toward camera',
    handoffCue: 'Launches rainbow bridge pulse across harbor',
  }),
  odin: freezeProfile({
    id: 'odin',
    zoneId: 'backup',
    culture: 'Norse Vault Catacomb',
    roomName: 'Runestone Archive Vault',
    entranceId: 'catacomb_seal',
    entranceName: 'The Catacomb Seal',
    primaryProp: 'Oversized brass hourglass & rune cylinder rack',
    secondaryProp: 'Twin raven roost pillars',
    idleCue: 'Watches the sealed vault alcoves',
    telemetryCue: 'Turns hourglass on snapshot activity',
    focusCue: 'Taps rune staff against the archive lintel',
    handoffCue: 'Sends snapshot pulse up the chute to File System',
  }),
  gaia: freezeProfile({
    id: 'gaia',
    zoneId: 'kernel',
    culture: 'Primordial Earth Shrine',
    roomName: 'Root-Heart Sanctuary',
    entranceId: 'root_heart_iris',
    entranceName: 'The Root-Heart Iris',
    primaryProp: 'Levitating diamond crystal core / manifold wheel',
    secondaryProp: 'Root-wrapped copper & stone veins',
    idleCue: 'Steadies the quiet taproot pulse',
    telemetryCue: 'Pulses root veins to active system heartbeat',
    focusCue: 'Opens palms around the root core',
    handoffCue: 'Drives core energy up into Telemetry and Spine',
  }),
})

export function getGodProfile(godId) {
  return GOD_PROFILES[godId] ?? null
}

/**
 * Pure 4-state FSM tracking how a god interacts with their room props.
 * Priority: HANDOFF > USER_FOCUS > TELEMETRY_ACTIVE > IDLE.
 * Halts phase advancement cleanly when `frozen === true`.
 */
export function createGodInteractionController(godId) {
  const profile = getGodProfile(godId)
  let state = 'IDLE'
  let phase = 0
  let focusWeight = 0
  let workIntensity = 0
  let handoffPulse = 0
  let handoffTarget = null

  function triggerHandoff(targetZoneId = null) {
    handoffPulse = 1.0
    handoffTarget = targetZoneId
  }

  function step(dt, {focused = false, working = false, telemetryActive = false, handoffActive = false, frozen = false} = {}) {
    const safeDt = Number.isFinite(dt) && dt > 0 ? Math.min(0.2, dt) : 0
    if (!frozen) {
      phase += safeDt
      handoffPulse = Math.max(0, handoffPulse - safeDt * 0.65)
    }
    const isHandoff = Boolean(handoffActive || handoffPulse > 0.02)
    const isFocus = Boolean(focused)
    const isTelemetry = Boolean(working || telemetryActive)

    if (isHandoff) state = 'HANDOFF'
    else if (isFocus) state = 'USER_FOCUS'
    else if (isTelemetry) state = 'TELEMETRY_ACTIVE'
    else state = 'IDLE'

    if (!frozen) {
      const k = Math.min(1, safeDt * 5)
      focusWeight += ((isFocus ? 1 : 0) - focusWeight) * k
      workIntensity += ((isTelemetry || isHandoff ? 1 : 0) - workIntensity) * k
    }
    if (handoffPulse <= 0.02) handoffTarget = null
    return getSnapshot()
  }

  function getSnapshot() {
    const cue = state === 'HANDOFF'
      ? profile?.handoffCue
      : state === 'USER_FOCUS'
        ? profile?.focusCue
        : state === 'TELEMETRY_ACTIVE'
          ? profile?.telemetryCue
          : profile?.idleCue
    return {
      godId,
      zoneId: profile?.zoneId ?? null,
      state,
      phase,
      focusWeight,
      workIntensity,
      handoffPulse,
      handoffTarget,
      cue: cue ?? '',
    }
  }

  return {
    profile,
    triggerHandoff,
    step,
    getSnapshot,
    get state() { return state },
  }
}
