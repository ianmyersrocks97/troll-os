// Direct 1:1 imports from the unaltered read-only Horror Haunt repositories.
// Resolved by Vite aliases in client/build.mjs (never copied or modified).
// For plain Node unit tests, client/test/haunt-node-loader.mjs builds the identical shape.

import minotaurMod from '@haunt-minotaur/haunt.js'
import draculaMod from '@haunt-minotaur/dracula-haunt.js'
import queenMod from '@haunt-minotaur/queen-haunt.js'
import talosMod from '@haunt-minotaur/talos-haunt.js'
import golemMod from '@haunt-minotaur/golem-haunt.js'
import drownedMod from '@haunt-minotaur/drowned-haunt.js'
import clownMod from '@haunt-minotaur/clown-haunt.js'
import werewolfMod from '@haunt-minotaur/werewolf-haunt.js'
import cerberusMod from '@haunt-minotaur/cerberus-haunt.js'
import fairyMod from '@haunt-minotaur/fairy-haunt.js'
import demonMod from '@haunt-minotaur/demon-haunt.js'
import trollMod from '@haunt-minotaur/troll-haunt.js'
import guardianMod from '@haunt-minotaur/guardian-haunt.js'
import floodMod from '@haunt-minotaur/flood-haunt.js'
import bruteMod from '@haunt-minotaur/brute-haunt.js'
import sageMod from '@haunt-minotaur/sage-haunt.js'
import lloronaMod from '@haunt-minotaur/llorona-haunt.js'
import leviathanMod from '@haunt-minotaur/leviathan-haunt.js'
import hunterMod from '@haunt-minotaur/hunter-haunt.js'
import darknessMod from '@haunt-minotaur/darkness-haunt.js'
import pharaohMod from '@haunt-minotaur/pharaoh-haunt.js'
import mechMod from '@haunt-minotaur/mech-haunt.js'
import hangedMod from '@haunt-minotaur/hanged-haunt.js'
import krakenMod from '@haunt-minotaur/kraken-haunt.js'
import shoggothMod from '@haunt-minotaur/shoggoth-haunt.js'
import camazotzMod from '@haunt-minotaur/camazotz-haunt.js'
import moultMod from '@haunt-minotaur/moult-haunt.js'
import starSpawnMod from '@haunt-minotaur/star-spawn-haunt.js'
import lampMod from '@haunt-minotaur/lamp-haunt.js'
import deepOneMod from '@haunt-minotaur/deep-one-haunt.js'
import mimicMod from '@haunt-minotaur/mimic-haunt.js'
import spitterMod from '@haunt-minotaur/spitter-haunt.js'
import crimsonJackMod from '@haunt-minotaur/crimson-jack-haunt.js'
import scarecrowMod from '@haunt-minotaur/scarecrow-haunt.js'

import bagMod from '@haunt-minotaur/haunt-bag.js'
import shopMod from '@haunt-minotaur/haunt-shop.js'
import nightMod from '@haunt-minotaur/haunt-night.js'
import gameTypesMod from '@haunt-minotaur/game-types.js'
import contractMod from '@haunt-sandbox/contract.cjs'

import rosterMeta from 'virtual:haunt-roster-meta'
import badgeItems from '@haunt-unity-res/Badge/items.json'
import stylePresets from '@haunt-unity-res/HauntStyles/presets.json'
import {CLIPS as BADGE_CLIPS} from '@haunt-badge/clips.js'
import {gravity as badgeGravity, chain as badgeChain, isSwipe as badgeIsSwipe, clamp as badgeClamp} from '@haunt-badge/sway.js'

export const HAUNT_FACTORIES = Object.freeze({
  minotaur: minotaurMod.createHaunt,
  dracula: draculaMod.createDraculaHaunt,
  queen: queenMod.createQueenHaunt,
  talos: talosMod.createTalosHaunt,
  golem: golemMod.createGolemHaunt,
  drowned: drownedMod.createDrownedHaunt,
  clown: clownMod.createClownHaunt,
  werewolf: werewolfMod.createWerewolfHaunt,
  cerberus: cerberusMod.createCerberusHaunt,
  fairy: fairyMod.createFairyHaunt,
  demon: demonMod.createDemonHaunt,
  troll: trollMod.createTrollHaunt,
  guardian: guardianMod.createGuardianHaunt,
  flood: floodMod.createFloodHaunt,
  brute: bruteMod.createBruteHaunt,
  sage: sageMod.createSageHaunt,
  llorona: lloronaMod.createLloronaHaunt,
  leviathan: leviathanMod.createLeviathanHaunt,
  hunter: hunterMod.createHunterHaunt,
  darkness: darknessMod.createDarknessHaunt,
  pharaoh: pharaohMod.createPharaohHaunt,
  mech: mechMod.createMechHaunt,
  hanged: hangedMod.createHangedHaunt,
  kraken: krakenMod.createKrakenHaunt,
  shoggoth: shoggothMod.createShoggothHaunt,
  camazotz: camazotzMod.createCamazotzHaunt,
  moult: moultMod.createMoultHaunt,
  'star-spawn': starSpawnMod.createStarSpawnHaunt,
  lamp: lampMod.createLampHaunt,
  'deep-one': deepOneMod.createDeepOneHaunt,
  mimic: mimicMod.createMimicHaunt,
  spitter: spitterMod.createSpitterHaunt,
  'crimson-jack': crimsonJackMod.createCrimsonJackHaunt,
  scarecrow: scarecrowMod.createScarecrowHaunt,
})

export const HAUNT_IDS = Object.freeze(Object.keys(HAUNT_FACTORIES))

export const HAUNT_IMPORTS = Object.freeze({
  factories: HAUNT_FACTORIES,
  hauntIds: HAUNT_IDS,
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
  badgeClips: BADGE_CLIPS,
  badgeSway: {gravity: badgeGravity, chain: badgeChain, isSwipe: badgeIsSwipe, clamp: badgeClamp},
})

export default HAUNT_IMPORTS
