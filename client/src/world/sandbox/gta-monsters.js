// GTA-Style Escalating Wanted Heat & 3D Monster Incursion System (normal multi-tone 3D shading in unified ASCII).
// Starts peaceful (0★) so you can GTA around & beat up regular citizens; punching citizens & especially unleashing
// more and more abilities rapidly climbs Wanted Stars (1★..5★) and brings waves of increasingly huge sculpted 3D monsters
// into the city. Each biome has its own people, beasts, monsters and one kaiju (SHA-256 verified GLBs from arena/monsters and arena/bodies).
import {resolveFinishParams, applyAsciiKeyLight} from './myr5-shading.js'
import {printBody} from './printed-body.js'
import {loadBody} from './still-body.js'
import {bindActor, poseMonster} from './actor-rig.js'
import {tagAsciiMaterial} from '../../../../scaffold/interface/genesis/arena/realm-ascii-shader.mjs'

export const WANTED_TIERS = Object.freeze([
  {stars: 0, minHeat: 0, maxActive: 0, spawnInterval: 99, label: 'Calm City', kinds: []},
  {stars: 1, minHeat: 12, maxActive: 2, spawnInterval: 4.5, label: 'Street Stalkers', kinds: ['person']},
  {stars: 2, minHeat: 30, maxActive: 4, spawnInterval: 3.6, label: 'Monster Pack', kinds: ['person', 'beast']},
  {stars: 3, minHeat: 50, maxActive: 6, spawnInterval: 3.0, label: 'Heavy Breakers', kinds: ['person', 'beast', 'monster']},
  {stars: 4, minHeat: 72, maxActive: 8, spawnInterval: 2.5, label: 'City Siege', kinds: ['beast', 'monster']},
  {stars: 5, minHeat: 90, maxActive: 10, spawnInterval: 2.2, label: 'Kaiju Apocalypse', kinds: ['beast', 'monster', 'kaiju']},
])

// Every enemy lives in one biome only. person: about your size. beast: runs or flies. monster: twice you. kaiju: over the roofs.
export const MONSTER_ARCHETYPES = Object.freeze({
  // Classic: the streets' own
  werewolf: {biome: 'classic', kind: 'beast', name: 'Crash Stalker', height: 2.7, hp: 4, speed: 5.4, reach: 2.7, damage: 1, color: '#6e7688', underbelly: '#b8a898', crest: '#303444', eye: '#ffba42', finish: 'matte', hover: 0},
  'm-wolf': {biome: 'classic', kind: 'beast', name: 'Mane Prowler', height: 3, hp: 6, speed: 5, reach: 2.8, damage: 1, color: '#8a7458', underbelly: '#cbb48e', crest: '#3a2c20', eye: '#ffd24a', finish: 'matte', hover: 0},
  'crimson-jack': {biome: 'classic', kind: 'person', name: 'Crimson Jack', height: 2.2, hp: 4, speed: 4.6, reach: 2.6, damage: 1, color: '#a02834', underbelly: '#d8b8a0', crest: '#2a1016', eye: '#ffb0a0', finish: 'matte', hover: 0},
  'm-stalker': {biome: 'classic', kind: 'person', name: 'The Butcher', height: 2.4, hp: 6, speed: 3.8, reach: 2.6, damage: 1, color: '#7c6a58', underbelly: '#c8a488', crest: '#3a2a24', eye: '#ff8a5a', finish: 'matte', hover: 0},
  troll: {biome: 'classic', kind: 'monster', name: 'Slab Troll', height: 4.7, hp: 11, speed: 3.5, reach: 4.2, damage: 1, color: '#58826a', underbelly: '#a8c9a0', crest: '#263c30', eye: '#d8ff66', finish: 'matte', hover: 0},
  brute: {biome: 'classic', kind: 'monster', name: 'Street Crusher', height: 4.2, hp: 9, speed: 3.8, reach: 4, damage: 1, color: '#a87a4e', underbelly: '#e0be96', crest: '#3d2c1e', eye: '#ffe066', finish: 'brushed-metal', hover: 0},
  minotaur: {biome: 'classic', kind: 'kaiju', name: 'Iron Horn', height: 9, hp: 20, speed: 4.3, reach: 6.1, damage: 2, color: '#8a3c46', underbelly: '#d6a48e', crest: '#2e161c', eye: '#ff9e4a', finish: 'matte', hover: 0},
  // Xenon: machines and visitors
  'm-spiderbot': {biome: 'xenon_crystal', kind: 'beast', name: 'Spider Drone', height: 1.9, hp: 5, speed: 5.6, reach: 2.6, damage: 1, color: '#8aa2bc', underbelly: '#d0e0ee', crest: '#2c3a50', eye: '#4ef8ff', finish: 'brushed-metal', hover: 0},
  'm-drone': {biome: 'xenon_crystal', kind: 'beast', name: 'Saucer', height: 2, hp: 4, speed: 5.4, reach: 2.6, damage: 1, color: '#9ab0c8', underbelly: '#dcecf8', crest: '#34465c', eye: '#7affea', finish: 'polished-metal', hover: 2.6},
  mimic: {biome: 'xenon_crystal', kind: 'person', name: 'Mannequin', height: 2.1, hp: 4, speed: 4.4, reach: 2.6, damage: 1, color: '#b8c4d4', underbelly: '#eef4fa', crest: '#4a5870', eye: '#5bf5ff', finish: 'satin', hover: 0},
  'm-grey': {biome: 'xenon_crystal', kind: 'person', name: 'Grey Visitor', height: 2, hp: 4, speed: 4.8, reach: 2.6, damage: 1, color: '#9aa8a4', underbelly: '#d4e0da', crest: '#465450', eye: '#b8fbff', finish: 'satin', hover: 0},
  hunter: {biome: 'xenon_crystal', kind: 'monster', name: 'Trophy Hunter', height: 4, hp: 9, speed: 4.4, reach: 3.9, damage: 1, color: '#6a7a5c', underbelly: '#c4b48c', crest: '#2c3428', eye: '#c97dff', finish: 'brushed-metal', hover: 0},
  mech: {biome: 'xenon_crystal', kind: 'kaiju', name: 'Siege Mech', height: 9.6, hp: 20, speed: 3.7, reach: 6.3, damage: 2, color: '#7892ac', underbelly: '#c8dceb', crest: '#2b3648', eye: '#00f5ff', finish: 'polished-metal', hover: 0},
  // Crimson: roots, webs and old stories
  'm-spider': {biome: 'crimson_mycelia', kind: 'beast', name: 'Web Mother', height: 1.8, hp: 5, speed: 5.6, reach: 2.6, damage: 1, color: '#6a3048', underbelly: '#c08a84', crest: '#2a1020', eye: '#ff66cc', finish: 'matte', hover: 0},
  'm-root': {biome: 'crimson_mycelia', kind: 'beast', name: 'Walking Root', height: 3, hp: 6, speed: 3.8, reach: 2.8, damage: 1, color: '#7a5638', underbelly: '#b89464', crest: '#3a2418', eye: '#ffd166', finish: 'matte', hover: 0},
  'm-gnome': {biome: 'crimson_mycelia', kind: 'person', name: 'Grim Gnome', height: 1.5, hp: 4, speed: 4.6, reach: 2.6, damage: 1, color: '#b04848', underbelly: '#e0c4a0', crest: '#3c2a4c', eye: '#ffe066', finish: 'matte', hover: 0},
  scarecrow: {biome: 'crimson_mycelia', kind: 'person', name: 'Scarecrow', height: 2.3, hp: 4, speed: 4.2, reach: 2.6, damage: 1, color: '#b08a4a', underbelly: '#dcc088', crest: '#4a3420', eye: '#ff9c42', finish: 'matte', hover: 0},
  lamp: {biome: 'crimson_mycelia', kind: 'monster', name: 'Briar Demon', height: 4.2, hp: 9, speed: 4.2, reach: 4, damage: 1, color: '#8a4a5a', underbelly: '#d08a80', crest: '#34141e', eye: '#ff6b8b', finish: 'matte', hover: 0},
  fairy: {biome: 'crimson_mycelia', kind: 'monster', name: 'Rot Fairy', height: 3, hp: 5, speed: 5.6, reach: 2.8, damage: 1, color: '#c878a0', underbelly: '#f4c8d4', crest: '#5a2448', eye: '#ffc27a', finish: 'pearl', hover: 1.4},
  queen: {biome: 'crimson_mycelia', kind: 'kaiju', name: 'Hive Queen', height: 9.4, hp: 20, speed: 4.2, reach: 6.2, damage: 2, color: '#b8488c', underbelly: '#f0a6cc', crest: '#36122c', eye: '#ff52e6', finish: 'shiny', hover: 0.4},
  // Reef: out of the water
  'deep-one': {biome: 'aether_reef', kind: 'beast', name: 'Deep One', height: 3.2, hp: 7, speed: 4.2, reach: 2.9, damage: 1, color: '#3f8a7a', underbelly: '#a8d8b8', crest: '#173a38', eye: '#d4ff8c', finish: 'shiny', hover: 0},
  drowned: {biome: 'aether_reef', kind: 'person', name: 'The Drowned', height: 2.2, hp: 4, speed: 3.8, reach: 2.6, damage: 1, color: '#5a8a86', underbelly: '#b0ccc0', crest: '#1c3c40', eye: '#8cffcb', finish: 'shiny', hover: 0},
  'm-cultist': {biome: 'aether_reef', kind: 'person', name: 'Tide Cultist', height: 2.4, hp: 5, speed: 4.2, reach: 2.6, damage: 1, color: '#3c6a74', underbelly: '#b8c8a8', crest: '#14282e', eye: '#78ffe0', finish: 'matte', hover: 0},
  llorona: {biome: 'aether_reef', kind: 'monster', name: 'La Llorona', height: 3.4, hp: 7, speed: 5, reach: 3.7, damage: 1, color: '#a8ccc8', underbelly: '#e8f4f0', crest: '#3a5a60', eye: '#d4ffe8', finish: 'satin', hover: 0.6},
  shoggoth: {biome: 'aether_reef', kind: 'monster', name: 'Void Mass', height: 5.2, hp: 14, speed: 3.6, reach: 4.4, damage: 1, color: '#389e92', underbelly: '#92f0dc', crest: '#14383a', eye: '#68ff9e', finish: 'shiny', hover: 0},
  kraken: {biome: 'aether_reef', kind: 'kaiju', name: 'Abyss Kraken', height: 11, hp: 26, speed: 3.2, reach: 6.9, damage: 2, color: '#c43e58', underbelly: '#f5a0a8', crest: '#3a1020', eye: '#ffd154', finish: 'polished-metal', hover: 0},
  // Volt: night people
  'm-bat': {biome: 'obsidian_volt', kind: 'beast', name: 'Horned Bat', height: 3, hp: 5, speed: 5.6, reach: 2.8, damage: 1, color: '#5a3f96', underbelly: '#a88ae0', crest: '#1e1238', eye: '#ff52d9', finish: 'satin', hover: 1.4},
  camazotz: {biome: 'obsidian_volt', kind: 'beast', name: 'Night Wing', height: 3, hp: 4, speed: 5.8, reach: 2.8, damage: 1, color: '#6b4ba8', underbelly: '#b894e8', crest: '#22143c', eye: '#4ef8ff', finish: 'satin', hover: 1.3},
  dracula: {biome: 'obsidian_volt', kind: 'person', name: 'The Count', height: 2.3, hp: 6, speed: 4.8, reach: 2.6, damage: 1, color: '#4a2f5c', underbelly: '#d8c4d0', crest: '#160c20', eye: '#ff4d6a', finish: 'satin', hover: 0},
  clown: {biome: 'obsidian_volt', kind: 'person', name: 'Hammer Clown', height: 2.6, hp: 6, speed: 4.4, reach: 2.6, damage: 1, color: '#d85a8c', underbelly: '#f4ead8', crest: '#3c4fb0', eye: '#5df2ff', finish: 'glaze', hover: 0},
  moult: {biome: 'obsidian_volt', kind: 'monster', name: 'Moult', height: 4, hp: 9, speed: 5.2, reach: 3.9, damage: 1, color: '#4c4a72', underbelly: '#9a98c8', crest: '#161528', eye: '#b388ff', finish: 'shiny', hover: 0},
  darkness: {biome: 'obsidian_volt', kind: 'monster', name: 'Living Dark', height: 3.8, hp: 7, speed: 4.8, reach: 3.8, damage: 1, color: '#3a2c5c', underbelly: '#8c7cc0', crest: '#0e0a1c', eye: '#ff4df0', finish: 'matte', hover: 0.7},
  'star-spawn': {biome: 'obsidian_volt', kind: 'kaiju', name: 'Star Spawn', height: 10, hp: 24, speed: 3.2, reach: 6.5, damage: 2, color: '#6a48b0', underbelly: '#b8a0f0', crest: '#1c1034', eye: '#5df2ff', finish: 'shiny', hover: 0},
  // Forge: fire and iron
  cerberus: {biome: 'ember_forge', kind: 'beast', name: 'Dread Hound', height: 2.5, hp: 6, speed: 5.6, reach: 2.6, damage: 1, color: '#a8523b', underbelly: '#dfb08c', crest: '#381814', eye: '#ff6e42', finish: 'matte', hover: 0},
  'm-imp': {biome: 'ember_forge', kind: 'beast', name: 'Cinder Imp', height: 2.6, hp: 4, speed: 5.8, reach: 2.6, damage: 1, color: '#b84a2c', underbelly: '#f0a868', crest: '#3a1410', eye: '#ffd858', finish: 'satin', hover: 1.2},
  'm-thrall': {biome: 'ember_forge', kind: 'person', name: 'Fire Thrall', height: 2.5, hp: 6, speed: 4.6, reach: 2.6, damage: 1, color: '#8a3428', underbelly: '#d89a78', crest: '#2c1212', eye: '#ff9a3c', finish: 'matte', hover: 0},
  demon: {biome: 'ember_forge', kind: 'person', name: 'Ember Fiend', height: 2.9, hp: 5, speed: 4.9, reach: 2.8, damage: 1, color: '#c8424c', underbelly: '#f09468', crest: '#3e1422', eye: '#ffd858', finish: 'satin', hover: 0},
  spitter: {biome: 'ember_forge', kind: 'monster', name: 'Slag Spitter', height: 3.8, hp: 9, speed: 3.6, reach: 3.8, damage: 1, color: '#8a6a54', underbelly: '#d0a880', crest: '#38261e', eye: '#ff7a2a', finish: 'matte', hover: 0},
  talos: {biome: 'ember_forge', kind: 'monster', name: 'Talos', height: 4.8, hp: 13, speed: 3.6, reach: 4.3, damage: 1, color: '#b8864a', underbelly: '#e8c488', crest: '#4a3018', eye: '#ffb04a', finish: 'polished-metal', hover: 0},
  golem: {biome: 'ember_forge', kind: 'kaiju', name: 'Forge Golem', height: 9.4, hp: 24, speed: 3, reach: 6.2, damage: 2, color: '#6a5a54', underbelly: '#a88c7c', crest: '#2a201e', eye: '#ff6a20', finish: 'matte', hover: 0},
  // Desert: tombs and sand
  'm-hound': {biome: 'red_desert', kind: 'beast', name: 'Tomb Hound', height: 2.3, hp: 6, speed: 5.8, reach: 2.6, damage: 1, color: '#a87a48', underbelly: '#e0c08c', crest: '#4a2e1c', eye: '#46d0d8', finish: 'matte', hover: 0},
  'm-zombie': {biome: 'red_desert', kind: 'person', name: 'Grave Runner', height: 2.2, hp: 4, speed: 4.8, reach: 2.6, damage: 1, color: '#9a8a64', underbelly: '#d0c49c', crest: '#4a3c28', eye: '#ffcf7a', finish: 'matte', hover: 0},
  sage: {biome: 'red_desert', kind: 'person', name: 'Dune Sage', height: 2.4, hp: 5, speed: 4, reach: 2.6, damage: 1, color: '#b06a3c', underbelly: '#e8d0a4', crest: '#3a2430', eye: '#3fb8c8', finish: 'matte', hover: 0},
  'm-wraith': {biome: 'red_desert', kind: 'monster', name: 'Sand Bride', height: 3.2, hp: 6, speed: 5.2, reach: 2.9, damage: 1, color: '#d8c09a', underbelly: '#f4e8cc', crest: '#7a5a40', eye: '#ffe2ae', finish: 'satin', hover: 0.6},
  pharaoh: {biome: 'red_desert', kind: 'monster', name: 'Bone Pharaoh', height: 3.8, hp: 9, speed: 4, reach: 3.8, damage: 1, color: '#d0b070', underbelly: '#f0e4c0', crest: '#2c4a78', eye: '#46d0d8', finish: 'matte', hover: 0},
  leviathan: {biome: 'red_desert', kind: 'kaiju', name: 'Sky Leviathan', height: 10, hp: 22, speed: 3.4, reach: 6.5, damage: 2, color: '#469ac8', underbelly: '#b4ecff', crest: '#163656', eye: '#00f5ff', finish: 'polished-metal', hover: 0.8},
})
/** Who may come at this many stars, smallest first. */
export const poolFor = (tier, biome) => tier.kinds.flatMap(kind => Object.keys(MONSTER_ARCHETYPES).filter(id => MONSTER_ARCHETYPES[id].biome === biome && MONSTER_ARCHETYPES[id].kind === kind))

/**
 * Creates a natural multi-tone shaded 3D monster material (dorsal armor/crest, lighter front chest/underbelly,
 * sculpted crevice contrast, and luminous head/chest accents) instead of a flat single-color block.
 */
export function createMonsterShadedMaterial(THREE, arch, painted = false, lean = false) {
  const f = resolveFinishParams(arch.finish)
  const mat = new THREE.MeshPhysicalMaterial({
    color: new THREE.Color(arch.color),
    roughness: f.roughness,
    metalness: f.metalness,
    clearcoat: f.clearcoat,
    clearcoatRoughness: f.clearcoatRoughness,
    envMapIntensity: f.envMapIntensity,
    vertexColors: painted,
  })
  const uBelly = {value: new THREE.Color(arch.underbelly || '#d8ccb8')}
  const uCrest = {value: new THREE.Color(arch.crest || '#262034')}
  const uEye = {value: new THREE.Color(arch.eye || '#00f5ff')}
  mat.onBeforeCompile = s => {
    s.uniforms.uBelly = uBelly
    s.uniforms.uCrest = uCrest
    s.uniforms.uEye = uEye
    s.vertexShader = s.vertexShader
      .replace('#include <common>', '#include <common>\nvarying vec3 vMobPos,vMobNorm;')
      .replace('#include <begin_vertex>', '#include <begin_vertex>\nvMobPos=position;vMobNorm=normalize(normal);')
    s.fragmentShader = s.fragmentShader
      .replace('#include <common>', '#include <common>\nuniform vec3 uBelly,uCrest,uEye;\nvarying vec3 vMobPos,vMobNorm;')
      .replace('#include <color_fragment>', /* glsl */`
#include <color_fragment>
float frontMask=smoothstep(0.05,0.68,vMobNorm.z)*smoothstep(0.18,0.45,vMobPos.y)*smoothstep(0.84,0.58,vMobPos.y);
float dorsalMask=clamp(smoothstep(0.15,0.75,vMobNorm.y)*0.65+smoothstep(-0.05,-0.65,vMobNorm.z)*0.55+smoothstep(0.76,0.98,vMobPos.y)*0.35,0.,1.);
float footAO=mix(0.68,1.08,smoothstep(0.0,0.32,vMobPos.y));
float ridge=0.90+0.16*sin(vMobPos.y*28.0+abs(vMobPos.x)*14.0);
diffuseColor.rgb=mix(diffuseColor.rgb,uBelly,frontMask*0.62);
diffuseColor.rgb=mix(diffuseColor.rgb,uCrest,dorsalMask*0.56);
diffuseColor.rgb*=footAO*ridge;`)
      .replace('#include <emissivemap_fragment>', /* glsl */`
#include <emissivemap_fragment>
float eyeBand=smoothstep(0.06,0.0,abs(vMobPos.y-0.83))*smoothstep(0.35,0.72,vMobNorm.z)*smoothstep(0.14,0.02,abs(abs(vMobPos.x)-0.075));
float chestSeam=smoothstep(0.05,0.0,abs(vMobPos.y-0.56))*smoothstep(0.55,0.88,vMobNorm.z)*smoothstep(0.10,0.0,abs(vMobPos.x));
totalEmissiveRadiance+=uEye*(eyeBand*1.8+chestSeam*0.55);`)
  }
  mat.customProgramCacheKey = () => 'monster-multitone'
  applyAsciiKeyLight(mat, 0.56)
  tagAsciiMaterial(mat, arch.finish.includes('metal') ? 'metal' : 'character')
  printBody(mat, {lean})
  return mat
}

const TWO_LEGGED = new Set(['werewolf', 'm-wolf', 'm-root', 'deep-one']), NO_LEGS = new Set(['kraken', 'leviathan', 'star-spawn', 'shoggoth', 'm-cultist'])

export const SPELL_HEAT_COST = Object.freeze({
  'genie.cleave': 14,
  'genie.blue': 15,
  'genie.purple': 22,
  'genie.domain': 24,
  'zeus.keraunos_chain': 19,
  'pele.caldera_forge': 18,
  'poseidon.tidal_surge': 16,
  'ganesh.obstacle_breaker': 17,
  'genie.sky_fist': 14,
})

export function wantedTierForHeat(heat) {
  const h = Math.max(0, Math.min(100, Number(heat) || 0))
  let tier = WANTED_TIERS[0]
  for (const t of WANTED_TIERS) if (h >= t.minHeat) tier = t
  return tier
}

export function heatForSpell(spellId) {
  return SPELL_HEAT_COST[spellId] ?? 15
}

export function formatWantedStars(stars) {
  const s = Math.max(0, Math.min(5, Math.round(stars)))
  return '★'.repeat(s) + '☆'.repeat(5 - s)
}

export function createGtaMonsters({
  THREE,
  GLTFLoader = null,
  bytesOf = null,
  scene,
  ground,
  burst = null,
  onWantedChange = null,
  onMonsterStrikePlayer = null,
  onMonsterDefeated = null,
  lean = false,
}) {
  const group = new THREE.Group()
  group.name = 'gta-escalating-monsters'
  scene.add(group)

  const loader = GLTFLoader ? new GLTFLoader() : null
  const geoCache = new Map()
  const matCache = new Map()
  const fallbackGeos = []
  const active = []
  let onGoreHit = null
  let heat = 0
  let stars = 0
  let quietTimer = 0
  let spawnTimer = 1.2
  let seq = 0
  let biome = 'classic'
  const v = new THREE.Vector3()
  const hitPos = new THREE.Vector3()

  function loadMonsterGeo(id) {
    if (geoCache.has(id)) return geoCache.get(id)
    const p = (async () => {
      const page = ['foe-', 'titan-'].map(p => p + id).find(p => typeof document !== 'undefined' && document.getElementById(p))
      if (loader && bytesOf && page) try { return await loadBody({THREE, loader, bytesOf, id: page}) } catch { /* fallback below */ }
      // Pure Node / headless fallback sculpted silhouette (never used when GLB template is present)
      const g = new THREE.IcosahedronGeometry(0.42, 1)
      g.scale(0.85, 1.18, 0.85)
      g.translate(0, 0.5, 0)
      fallbackGeos.push(g)
      return g
    })()
    geoCache.set(id, p)
    return p
  }

  function matOf(id) {
    if (!matCache.has(id)) matCache.set(id, createMonsterShadedMaterial(THREE, MONSTER_ARCHETYPES[id] ?? MONSTER_ARCHETYPES.werewolf, false, lean))
    return matCache.get(id)
  }
  /** Everybody of this biome drawn once, a speck, while the city loads: the first one to turn up in a fight no longer stops the picture. */
  function warm() {
    for (const id of Object.keys(MONSTER_ARCHETYPES)) if (MONSTER_ARCHETYPES[id].biome === biome && !geoCache.has(id)) loadMonsterGeo(id).then(geo => {
      const speck = bindActor(THREE,geo,matOf(id),id,legCount(id),bytesOf); speck.scale.setScalar(1e-4); speck.castShadow = !lean; speck.frustumCulled = false
      speck.onAfterRender = () => queueMicrotask(() => { speck.removeFromParent(); speck.skeleton.dispose() }); group.add(speck)
    })
  }

  function legCount(id) {
    const arch=MONSTER_ARCHETYPES[id]
    return arch?.hover ? 0 : arch?.kind === 'beast' && !TWO_LEGGED.has(id) ? 4 : NO_LEGS.has(id) ? 0 : 2
  }

  function spawnOne(kindId, aroundPos) {
    const arch = MONSTER_ARCHETYPES[kindId] ?? MONSTER_ARCHETYPES.werewolf
    const angle = Math.random() * Math.PI * 2
    const dist = 17 + Math.random() * 14
    const basePos = aroundPos ?? {x: -40, z: -11}
    const x = Math.max(-82, Math.min(115, basePos.x + Math.cos(angle) * dist))
    const z = Math.max(-115, Math.min(78, basePos.z + Math.sin(angle) * dist))
    const y = ground(x, z)

    const mat = matOf(kindId)

    const root = new THREE.Group()
    root.position.set(x, y, z)
    root.scale.setScalar(0.05)
    group.add(root)

    const m = {
      uid: `mob-${++seq}`,
      kind: kindId,
      arch,
      root,
      mesh: null,
      x, y, z,
      vx: 0, vy: 0, vz: 0,
      yaw: Math.atan2(basePos.x - x, basePos.z - z),
      hp: arch.hp,
      maxHp: arch.hp,
      grow: 0.05,
      hurt: 0,
      phase: Math.random() * Math.PI * 2,
      attackT: 0,
      attackCd: 1.4 + Math.random() * 1.2,
      gait: new THREE.Vector3(0, 0, legCount(kindId)),
      struck: false,
      dying: false,
      dieT: 0,
    }
    active.push(m)

    burst?.(new THREE.Vector3(x, y + 1.5, z), arch.color, 26, 4.5)

    loadMonsterGeo(kindId).then(geo => {
      if (m.removed) return
      const mesh = bindActor(THREE,geo,mat,kindId,m.gait.z,bytesOf)
      mesh.castShadow = !lean
      mesh.receiveShadow = false
      mesh.frustumCulled = false
      mesh.userData.monsterId = m.uid
      root.add(mesh)
      m.mesh = mesh
    })

    return m
  }

  function removeMonster(m) {
    m.removed = true
    m.mesh?.skeleton.dispose()
    m.root.removeFromParent()
    const idx = active.indexOf(m)
    if (idx >= 0) active.splice(idx, 1)
  }

  function syncStars(reason = '') {
    const tier = wantedTierForHeat(heat)
    if (tier.stars !== stars) {
      const prev = stars
      stars = tier.stars
      onWantedChange?.({stars, prev, heat, tier, activeCount: active.length, reason})
    }
    return tier
  }

  function damageMonster(m, damage, dirX, dirZ, force = 9, lift = 2.2) {
    if (m.dying) return false
    m.hp = Math.max(0, m.hp - damage)
    m.hurt = 1.0
    const len = Math.hypot(dirX, dirZ) || 1
    const massFactor = Math.max(0.22, 3.0 / m.arch.height)
    m.vx += (dirX / len) * force * massFactor
    m.vz += (dirZ / len) * force * massFactor
    m.vy = Math.max(m.vy, lift * massFactor)
    hitPos.set(m.x, m.y + m.arch.height * 0.55, m.z)
    burst?.(hitPos, m.hp <= 0 ? '#ffd08a' : m.arch.color, m.hp <= 0 ? 44 : 22, m.hp <= 0 ? 5.5 : 3.4)
    const killed = m.hp <= 0
    if (killed) {
      m.dying = true
      m.dieT = 0
    }
    onGoreHit?.(m, killed)
    if (killed) onMonsterDefeated?.(m)
    return killed
  }

  return {
    group,
    active,
    setGoreHit(handler) { onGoreHit = handler },
    get heat() { return heat },
    get stars() { return stars },
    get tier() { return wantedTierForHeat(heat) },
    get count() { return active.filter(m => !m.dying).length },

    /** Escalate Wanted Heat (e.g. punching citizens or casting abilities). */
    addHeat(amount, reason = 'mayhem', playerPos = null) {
      if (!Number.isFinite(amount) || amount <= 0) return wantedTierForHeat(heat)
      const prevStars = stars
      heat = Math.min(100, heat + amount)
      quietTimer = 0
      const tier = syncStars(reason)
      // On jumping to a new star tier, spawn a monster right away so escalation feels immediate!
      const pool = poolFor(tier, biome)
      if (tier.stars > prevStars && pool.length) {
        const cap = lean ? Math.max(1, Math.ceil(tier.maxActive * 0.7)) : tier.maxActive
        if (active.filter(m => !m.dying).length < cap) {
          // Prefer the biggest newly unlocked archetype on tier-up!
          const pickId = pool[pool.length - 1]
          spawnOne(pickId, playerPos)
          spawnTimer = Math.min(spawnTimer, 1.8)
        }
      }
      return tier
    },

    /** The enemies of another biome: whoever is still here from the last one leaves. */
    setBiome(id) {
      biome = id; warm()
      for (const m of active) if (!m.dying && m.arch.biome !== id) { m.dying = true; m.dieT = 0 }
    },

    /** Force-spawn a specific monster kind (useful for testing & boss surges). */
    spawn(kindId, aroundPos = null) {
      return spawnOne(kindId, aroundPos)
    },

    /** Player melee punch check against monsters. */
    punch(origin, forward, {reach = 4.8, damage = 1, force = 8.5, combo = 1} = {}) {
      let best = null
      for (const m of active) {
        if (m.dying) continue
        const targetY = m.y + Math.min(2.2, m.arch.height * 0.45)
        v.set(m.x - origin.x, targetY - origin.y, m.z - origin.z)
        const d = v.length()
        const effReach = reach + m.arch.height * 0.25
        if (d > effReach || d < 0.01) continue
        const dot = v.divideScalar(d).dot(forward)
        if (dot > 0.40 && (!best || d < best.d)) best = {d, m}
      }
      if (!best) return null
      const m = best.m
      const finDamage = combo >= 3 ? damage + 1 : damage
      const killed = damageMonster(m, finDamage, m.x - origin.x, m.z - origin.z, combo >= 3 ? force * 1.4 : force, combo >= 3 ? 3.5 : 1.8)
      quietTimer = 0
      return {hit: true, uid: m.uid, kind: m.kind, name: m.arch.name, killed, hp: m.hp, at: new THREE.Vector3(m.x, m.y + Math.min(2.0, m.arch.height * 0.5), m.z)}
    },

    /** One blow from the air fight, which does its own throwing. True when it fell. */
    strike(m, damage) { quietTimer = 0; const {vx, vy, vz} = m, fell = damageMonster(m, damage, 0, 1, 0, 0); m.vx = vx; m.vy = vy; m.vz = vz; return fell },

    /** Spell detonation AoE damage against monsters. */
    blast(at, radius = 7, force = 14, damage = 4) {
      let hits = 0, kills = 0
      for (const m of active) {
        if (m.dying) continue
        const dx = m.x - at.x, dz = m.z - at.z
        const d = Math.hypot(dx, dz)
        const effR = radius + m.arch.height * 0.35
        if (d <= effR) {
          const falloff = 1 - d / (effR + 1)
          const dmg = Math.max(2, Math.round(damage * (0.65 + falloff * 0.6)))
          const killed = damageMonster(m, dmg, dx || 0.1, dz || 0.1, force * (0.6 + falloff * 0.8), 3.6)
          hits++
          if (killed) kills++
        }
      }
      return {hits, kills}
    },

    hasTargetNear(origin, forward, reach = 4.8) {
      for (const m of active) {
        if (m.dying) continue
        v.set(m.x - origin.x, (m.y + Math.min(2.2, m.arch.height * 0.45)) - origin.y, m.z - origin.z)
        const d = v.length()
        if (d <= reach + m.arch.height * 0.25 && d > 0.01 && v.divideScalar(d).dot(forward) > 0.40) return true
      }
      return false
    },

    listTargets() {
      return active.filter(m => !m.dying).map(m => ({x: m.x, y: m.y + Math.min(2.4, m.arch.height * 0.5), z: m.z}))
    },

    reset() {
      for (const m of [...active]) removeMonster(m)
      heat = 0
      quietTimer = 0
      spawnTimer = 1.2
      syncStars('reset')
    },

    update(dt, playerPos, {frozen = false, guard = null, pilot = null} = {}) {
      if (frozen) return
      const tier = wantedTierForHeat(heat)
      const cap = lean ? Math.max(0, Math.ceil(tier.maxActive * 0.7)) : tier.maxActive

      // Cool down heat slowly after 15s of peace
      if (heat > 0) {
        quietTimer += dt
        if (quietTimer > 15) {
          heat = Math.max(0, heat - dt * 3.5)
          syncStars('cooldown')
        }
      }

      // Continuous escalating spawns up to active tier cap
      const pool = poolFor(tier, biome)
      if (tier.stars > 0 && pool.length && active.filter(m => !m.dying).length < cap) {
        spawnTimer -= dt
        if (spawnTimer <= 0) {
          spawnTimer = tier.spawnInterval
          // At 5 stars this biome's kaiju is always about.
          const boss = pool.find(id => MONSTER_ARCHETYPES[id].kind === 'kaiju')
          const pickId = boss && !active.some(m => !m.dying && m.kind === boss) ? boss : pool[Math.floor(Math.random() * pool.length)]
          spawnOne(pickId, playerPos)
        }
      }

      // If heat cooled back to 0★, dismiss remaining monsters gracefully
      if (tier.stars === 0) {
        for (const m of active) if (!m.dying) { m.dying = true; m.dieT = 0 }
      }

      for (const m of [...active]) {
        m.phase += dt * (2.6 + m.arch.speed * 0.55)
        m.recoil = Math.max(0,(m.recoil || 0)-dt*3.6)
        m.hurt = Math.max(0, m.hurt - dt * 3.2)

        if (m.dying) {
          poseMonster(m,dt,playerPos)
          m.dieT += dt
          const k = m.fling ? Math.min(1, Math.max(0, .72 - m.dieT) * 4) : Math.max(0, 1 - m.dieT * 1.4)
          m.root.scale.setScalar(m.arch.height * k)
          m.root.rotation.y += dt * 4.5
          if (m.fling) { m.x += m.fling.x * dt; m.y = Math.max(ground(m.x, m.z), m.y + m.fling.y * dt); m.z += m.fling.z * dt; m.fling.y -= 14 * dt; m.root.rotation.x -= dt * 9; m.root.position.x = m.x; m.root.position.z = m.z }
          m.root.position.y = m.y + m.dieT * 0.6
          if (m.dieT >= 0.72) removeMonster(m)
          continue
        }

        m.grow = Math.min(1, m.grow + dt * 1.8)
        const gy = ground(m.x, m.z)

        // While he flies they come up after him; the air fight moves them (sky-fight.js).
        const aloft = pilot?.(m, dt) ?? false
        if (m.dying) continue

        // Knockback & gravity
        if (aloft) { /* moved already */ } else if (Math.abs(m.vx) > 0.04 || Math.abs(m.vz) > 0.04 || m.y > gy + 0.02 || m.vy > 0) {
          m.x += m.vx * dt
          m.z += m.vz * dt
          m.vy -= 18 * dt
          m.y += m.vy * dt
          const newGy = ground(m.x, m.z)
          if (m.y <= newGy) {
            m.y = newGy
            m.vy = 0
            m.vx *= Math.max(0, 1 - dt * 7)
            m.vz *= Math.max(0, 1 - dt * 7)
          }
        } else {
          m.y = gy
        }

        // Soft separation from other active monsters so packs surround cleanly
        for (const other of active) {
          if (other === m || other.dying) continue
          const sx = m.x - other.x, sz = m.z - other.z
          const sd = Math.hypot(sx, sz)
          const minSep = (m.arch.height + other.arch.height) * 0.34
          if (sd > 0.01 && sd < minSep) {
            const push = ((minSep - sd) / minSep) * dt * 4.5
            m.x += (sx / sd) * push
            m.z += (sz / sd) * push
          }
        }

        // Chase & attack AI
        let leanPitch = 0
        let swayRoll = 0
        let bob = 0
        let walking = 0
        if (aloft) { leanPitch = m.pose.pitch; swayRoll = m.pose.roll } else if (playerPos) {
          const dx = playerPos.x - m.x, dz = playerPos.z - m.z
          const d = Math.hypot(dx, dz) || 0.01
          const wantYaw = Math.atan2(dx, dz)
          m.yaw += Math.atan2(Math.sin(wantYaw - m.yaw), Math.cos(wantYaw - m.yaw)) * Math.min(1, dt * 4.8)

          if (m.attackT > 0) {
            m.attackT += dt
            if (m.attackT < 0.48) {
              // Wind-up telegraph lean back
              leanPitch = -0.28 * (m.attackT / 0.48)
            } else if (m.attackT < 0.78) {
              // Lunge slam forward
              leanPitch = 0.42
              if (!m.struck) {
                m.struck = true
                burst?.(new THREE.Vector3(m.x + (dx / d) * (m.arch.reach * 0.6), m.y + 0.6, m.z + (dz / d) * (m.arch.reach * 0.6)), m.arch.color, 20, 3.6)
                if (d < m.arch.reach + 1.1 && !(typeof guard === 'function' && guard())) {
                  onMonsterStrikePlayer?.(m)
                }
              }
            } else {
              m.attackT = 0
              m.struck = false
              m.attackCd = 1.35 + Math.random() * 1.1
            }
          } else {
            m.attackCd = Math.max(0, m.attackCd - dt)
            if (d > m.arch.reach * 0.85) {
              const step = m.arch.speed * dt * (m.hurt > 0.2 ? 0.35 : 1)
              m.x += (dx / d) * step
              m.z += (dz / d) * step
              walking = 1
              swayRoll = Math.sin(m.phase) * 0.08
              bob = Math.abs(Math.sin(m.phase)) * Math.min(0.28, m.arch.height * 0.05)
              leanPitch = 0.08
            } else if (m.attackCd <= 0) {
              m.attackT = 0.01
              m.struck = false
            }
          }
        }

        m.gait.x = m.phase; m.gait.y += (walking - m.gait.y) * Math.min(1, dt * 8)
        poseMonster(m,dt,playerPos)
        if (!aloft && m.mesh?.isSkinnedMesh) { leanPitch *= .23; swayRoll *= .3; bob = 0 }
        const hoverLift = m.arch.hover > 0 ? m.arch.hover + Math.sin(m.phase * 0.7) * 0.35 : 0
        const hurtShake = m.hurt > 0 ? Math.sin(m.phase * 9) * 0.16 * m.hurt : 0
        const sc = m.arch.height * m.grow
        m.root.scale.setScalar(sc)
        m.root.position.set(m.x, m.y + hoverLift + bob, m.z)
        m.root.rotation.set(leanPitch - m.hurt * 0.25, m.yaw, swayRoll + hurtShake)
      }
    },

    dispose() {
      for (const m of [...active]) removeMonster(m)
      group.removeFromParent()
      for (const g of fallbackGeos) g.dispose()
      for (const m of matCache.values()) m.dispose()
      matCache.clear()
      for (const p of geoCache.values()) p.then(g => g.dispose?.(), () => {})
      geoCache.clear()
    },
  }
}
