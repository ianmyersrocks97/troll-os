// Who lives where. Seven biomes, one coach family each. Nothing here appears in two biomes:
// the adverts on the screens, the gods who walk under them, the coaches in the streets, the herds outside. Enemies: gta-monsters.js.
export const BIOME_LIFE = Object.freeze({
  classic:         {family: 'Stride Citadel',  ads: ['nike', 'hermes', 'apollo'],          gods: ['hermes', 'apollo', 'zeus', 'hera'],              herds: ['stomper', 'timber'], coaches: ['orbiter', 'fan', 'taper']},
  xenon_crystal:   {family: 'Orbit Arsenal',   ads: ['thor', 'odin', 'freya', 'skadi'],    gods: ['odin', 'atlas', 'daedalus'],                     herds: ['strider'],           coaches: ['lifter', 'manyarm', 'shard']},
  crimson_mycelia: {family: 'Thrustroot',      ads: ['gaia', 'saraswati'],                 gods: ['gaia', 'brigid', 'merlin'],                      herds: ['grazer'],            coaches: ['honeycomb', 'blob', 'ring']},
  aether_reef:     {family: 'Stillwave',       ads: ['athena', 'iris'],                    gods: ['athena', 'iris', 'poseidon'],                    herds: ['drifter'],           coaches: ['octopus', 'ghost', 'petal']},
  obsidian_volt:   {family: 'Pulseway',        ads: ['bastet', 'amun', 'janus'],           gods: ['loki', 'cerberus'],                              herds: ['hound'],             coaches: ['lume', 'pulse', 'hoop']},
  ember_forge:     {family: 'Pressforge',      ads: ['hephaestus', 'vulcan', 'hestia'],    gods: ['hephaestus', 'pele', 'prometheus', 'golem'],     herds: ['ram', 'crawler'],    coaches: ['wedge', 'horned', 'pyramid']},
  red_desert:      {family: 'Moltguard',       ads: ['khepri', 'thoth', 'anubis'],         gods: ['thoth', 'anubis', 'ganesh'],                     herds: ['dragon'],            coaches: ['clay', 'cone', 'anvil']},
})
export const lifeOf = biome => BIOME_LIFE[biome] ?? BIOME_LIFE.classic

/** The adverts' words, as given: headline, second line, path. */
export const AD_TEXT = Object.freeze({
  hephaestus: ['HEPHAESTUS: FORGE RAW COMPUTE OFFLINE', 'HIVE LOCAL KERNEL QUEUES • ZERO CLOUD PIPELINES', 'MOM INC. • mominc.online/forge • HIVE v4'],
  athena: ['ATHENA: WISDOM STAYS LOCAL', 'LOCAL REASONING • OWN YOUR INTELLIGENCE', 'MOM INC. • mominc.online/cognition • POWERED BY HIVE v4'],
  hermes: ['HERMES: INSTANT MESSAGE PASSING', 'HIVE MCP TOOL ROUTING • SUB-MILLISECOND INTER-AGENT BUS', 'MOM INC. • mominc.online/route • HIVE v4'],
  thor: ['THOR: RAW GPU ACCELERATION', 'MAXIMUM VRAM ALLOCATION • 100% LOCAL COMPUTE THUNDER', 'MOM INC. • mominc.online/accelerate • HIVE v4'],
  apollo: ['APOLLO: PRECISION MOTION TRACKING', 'REAL-TIME POSE ESTIMATION • CAMERA-BASED COMPUTER VISION', 'MOM INC. • mominc.online/motion • HIVE v4'],
  odin: ['ODIN: YOUR ALL-SEEING LOCAL VAULT', 'PERSISTENT KNOWLEDGE GRAPH • ZERO-CLOUD MEMORY ARCHIVE', 'MOM INC. • mominc.online/vault • HIVE v4'],
  thoth: ['THOTH: FLAWLESS LOCAL SCRIBING', 'AUDIO TRANSCRIPTION • SEMANTIC LOGGING • 100% PRIVATE', 'MOM INC. • mominc.online/scribe • HIVE v4'],
  anubis: ['ANUBIS: RESURRECT YOUR STATE', 'CRASH RECOVERY • PERSISTENT CHECKPOINTING • NEVER LOSE A RUN', 'MOM INC. • mominc.online/state • HIVE v4'],
  gaia: ['GAIA: GROUND YOUR DATA IN THE SANDBOX', 'HARDWARE RESOURCE ISOLATION • STRICT LOCAL SANDBOX BOUNDARIES', 'MOM INC. • mominc.online/sandbox • HIVE v4'],
  janus: ['JANUS: DUAL-ZONE GATEWAY', 'LOCAL-TO-HOST ROUTING • SECURE BOUNDARY MANAGEMENT', 'MOM INC. • mominc.online/gateway • HIVE v4'],
  saraswati: ['SARASWATI: AUTOMATED CODE GENERATION', 'SYNTACTIC VERIFICATION • LOCAL CODE SYNTHESIS', 'MOM INC. • mominc.online/code • HIVE v4'],
  freya: ['FREYA: HARMONIOUS AGENT SWARMS', 'MULTI-AGENT COLLABORATION • AUTONOMOUS SWARM ORCHESTRATION', 'MOM INC. • mominc.online/swarm • HIVE v4'],
  vulcan: ['VULCAN: BARE-METAL HARDWARE MASTERY', 'LOW-LEVEL GPU DRIVER OPTIMIZATION • MAXIMUM HARDWARE PERFORMANCE', 'MOM INC. • mominc.online/metal • HIVE v4'],
  iris: ['IRIS: BRING THE 3D HOLOGRAPHIC WORLD TO LIFE', 'WEBGL2 RENDERING • DISPLAY PROJECTION MAPPING • SPATIAL VISUALS', 'MOM INC. • mominc.online/display • HIVE v4'],
  hestia: ['HESTIA: GUARD THE HEARTH. SECURE THE CORE.', 'LOCAL HOST FIREWALL • ABSOLUTE DATA PRIVACY • ZERO EXTERNAL LEAKS', 'MOM INC. • mominc.online/hearth • HIVE v4'],
  khepri: ['KHEPRI: CONTINUAL LOCAL ADAPTATION', 'DYNAMIC FINE-TUNING • EVOLVING WEIGHTS • SELF-REFINING MODELS', 'MOM INC. • mominc.online/adapt • HIVE v4'],
  skadi: ['SKADI: LOCK DATA DOWN IN COLD STORAGE', 'ZERO-LEAK LOCAL ARCHIVING • ENCRYPTED LONG-TERM PRESERVATION', 'MOM INC. • mominc.online/archive • HIVE v4'],
  bastet: ['BASTET: THE SILENT SENTRY OF YOUR SYSTEM', 'BACKGROUND DAEMON GUARDIAN • IDLE RESOURCE PROTECTION', 'MOM INC. • mominc.online/guard • HIVE v4'],
  amun: ['AMUN: HIDDEN COMPUTE, ABSOLUTE PRIVACY', 'ENCRYPTED INFERENCE • INVISIBLE LOCAL EXECUTION • 100% UNTRACKABLE', 'MOM INC. • mominc.online/privacy • HIVE v4'],
  nike: ['NIKE: VICTORY IN MILLISECONDS', 'LOW-LATENCY REAL-TIME PERFORMANCE • MOTION-TRACKED FITNESS PIPELINES', 'MOM INC. • mominc.online/performance • HIVE v4'],
})
