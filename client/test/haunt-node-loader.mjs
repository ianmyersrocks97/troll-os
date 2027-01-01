// Node-only loader mirroring client/src/world/basement/haunt-imports.js for unit tests.
// Reads directly from the three unaltered read-only Horror Haunt repositories.
import {createRequire} from 'node:module'
import {readFileSync} from 'node:fs'
import {join, resolve} from 'node:path'
import {pathToFileURL} from 'node:url'

const require = createRequire(import.meta.url)

export const HAUNT_REPO_ROOT = resolve(process.env.HAUNT_REPO_ROOT || 'C:/AR-Party-Horror')
export const HAUNT_NATIVE_ROOT = resolve(process.env.HAUNT_NATIVE_ROOT || 'C:/haunt-work/native-urp')
export const HAUNT_BADGE_ROOT = resolve(process.env.HAUNT_BADGE_ROOT || 'D:/Repos/haunt-badge')

const mino = join(HAUNT_REPO_ROOT, 'gameplay-dev', 'minotaur')
const sbox = join(HAUNT_REPO_ROOT, 'gameplay-dev', 'minotaur-scene', 'sandbox')
const ures = join(HAUNT_NATIVE_ROOT, 'phone', 'Assets', 'Resources')
const bsite = join(HAUNT_BADGE_ROOT, 'site')

const FACTORY_SPECS = [
  ['minotaur', 'haunt.js', 'createHaunt'],
  ['dracula', 'dracula-haunt.js', 'createDraculaHaunt'],
  ['queen', 'queen-haunt.js', 'createQueenHaunt'],
  ['talos', 'talos-haunt.js', 'createTalosHaunt'],
  ['golem', 'golem-haunt.js', 'createGolemHaunt'],
  ['drowned', 'drowned-haunt.js', 'createDrownedHaunt'],
  ['clown', 'clown-haunt.js', 'createClownHaunt'],
  ['werewolf', 'werewolf-haunt.js', 'createWerewolfHaunt'],
  ['cerberus', 'cerberus-haunt.js', 'createCerberusHaunt'],
  ['fairy', 'fairy-haunt.js', 'createFairyHaunt'],
  ['demon', 'demon-haunt.js', 'createDemonHaunt'],
  ['troll', 'troll-haunt.js', 'createTrollHaunt'],
  ['guardian', 'guardian-haunt.js', 'createGuardianHaunt'],
  ['flood', 'flood-haunt.js', 'createFloodHaunt'],
  ['brute', 'brute-haunt.js', 'createBruteHaunt'],
  ['sage', 'sage-haunt.js', 'createSageHaunt'],
  ['llorona', 'llorona-haunt.js', 'createLloronaHaunt'],
  ['leviathan', 'leviathan-haunt.js', 'createLeviathanHaunt'],
  ['hunter', 'hunter-haunt.js', 'createHunterHaunt'],
  ['darkness', 'darkness-haunt.js', 'createDarknessHaunt'],
  ['pharaoh', 'pharaoh-haunt.js', 'createPharaohHaunt'],
  ['mech', 'mech-haunt.js', 'createMechHaunt'],
  ['hanged', 'hanged-haunt.js', 'createHangedHaunt'],
  ['kraken', 'kraken-haunt.js', 'createKrakenHaunt'],
  ['shoggoth', 'shoggoth-haunt.js', 'createShoggothHaunt'],
  ['camazotz', 'camazotz-haunt.js', 'createCamazotzHaunt'],
  ['moult', 'moult-haunt.js', 'createMoultHaunt'],
  ['star-spawn', 'star-spawn-haunt.js', 'createStarSpawnHaunt'],
  ['lamp', 'lamp-haunt.js', 'createLampHaunt'],
  ['deep-one', 'deep-one-haunt.js', 'createDeepOneHaunt'],
  ['mimic', 'mimic-haunt.js', 'createMimicHaunt'],
  ['spitter', 'spitter-haunt.js', 'createSpitterHaunt'],
  ['crimson-jack', 'crimson-jack-haunt.js', 'createCrimsonJackHaunt'],
  ['scarecrow', 'scarecrow-haunt.js', 'createScarecrowHaunt'],
]

export async function loadNodeHauntImports() {
  const factories = {}
  for (const [id, file, fn] of FACTORY_SPECS) {
    factories[id] = require(join(mino, file))[fn]
  }
  const minotaurMod = require(join(mino, 'haunt.js'))
  const bagMod = require(join(mino, 'haunt-bag.js'))
  const shopMod = require(join(mino, 'haunt-shop.js'))
  const nightMod = require(join(mino, 'haunt-night.js'))
  const gameTypesMod = require(join(mino, 'game-types.js'))
  const contractMod = require(join(sbox, 'contract.cjs'))
  const rawRoster = JSON.parse(readFileSync(join(sbox, 'content', 'full-roster.json'), 'utf8'))
  const rosterMeta = {
    version: rawRoster.version,
    headlineCount: rawRoster.headlineCount,
    beliefs: (rawRoster.beliefs || []).map(({id, name}) => ({id, name})),
    professions: (rawRoster.professions || []).map(({id, name}) => ({id, name})),
    itemCount: (rawRoster.items || []).length,
  }
  const badgeItems = JSON.parse(readFileSync(join(ures, 'Badge', 'items.json'), 'utf8'))
  const stylePresets = JSON.parse(readFileSync(join(ures, 'HauntStyles', 'presets.json'), 'utf8'))
  const {CLIPS} = await import(pathToFileURL(join(bsite, 'clips.js')).href)
  const sway = await import(pathToFileURL(join(bsite, 'sway.js')).href)
  return Object.freeze({
    factories: Object.freeze(factories),
    hauntIds: Object.freeze(Object.keys(factories)),
    attackConfig: minotaurMod.ATTACK_CONFIG,
    shopCatalog: minotaurMod.SHOP_CATALOG,
    hauntProfessions: minotaurMod.HAUNT_PROFESSIONS,
    withBag: bagMod.withBag,
    bagItems: bagMod.BAG_ITEMS,
    bagData: bagMod.BAG_DATA,
    bagCommands: bagMod.BAG_COMMANDS,
    withShop: shopMod.withShop,
    withNight: nightMod.withNight,
    createNight: nightMod.createNight,
    pickHaunt: nightMod.pickHaunt,
    levelFor: nightMod.levelFor,
    hauntsMeta: nightMod.HAUNTS,
    minPlayers: nightMod.MIN_PLAYERS,
    nightCommands: nightMod.NIGHT_COMMANDS,
    lessons: nightMod.LESSONS,
    gameTypes: gameTypesMod.GAME_TYPES,
    defaultGameType: gameTypesMod.DEFAULT_HAUNT_GAME_TYPE,
    genres: gameTypesMod.GENRES,
    archetypeNames: gameTypesMod.ARCHETYPE_NAMES,
    createGameTypeOverlay: gameTypesMod.createGameTypeOverlay,
    contract: contractMod,
    rosterMeta,
    badgeItems,
    stylePresets,
    badgeClips: CLIPS,
    badgeSway: sway,
  })
}
