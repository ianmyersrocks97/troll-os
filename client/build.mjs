// Builds WorldTree.local.html: one file, nothing fetched. Same pinned inputs as the arena.
//   CITY_ROOT=D:/hive-work/city-pin-b42edd3 node client/build.mjs [--check]
import {createHash} from 'node:crypto'
import {existsSync, readdirSync, readFileSync, writeFileSync} from 'node:fs'
import {join, resolve} from 'node:path'
import {pathToFileURL} from 'node:url'
import {cityRequire, pinned} from '../scaffold/interface/grid05a/build.mjs'
import {FONT, bundle, godPacks, handTracking, licences, root, template, titanPack, verified} from '../scaffold/interface/genesis/arena/build-arena.mjs'
import {threePlugin} from '../scaffold/interface/genesis/spatial/build-art.mjs'
import {GODS} from '../scaffold/interface/genesis/arena/roster.mjs'
import {TITANS} from '../scaffold/interface/genesis/arena/clips.mjs'
import {LBF_TEXTURES} from '../scaffold/interface/genesis/arena/materials/lbf-shader-pack.mjs'
import rigs from './src/world/sandbox/actor-rigs.json' with {type: 'json'}
import life from './src/world/sandbox/life-lock.json' with {type: 'json'}
import walkers from './src/world/sandbox/walker-lock.json' with {type: 'json'}
import boardInventory from '../scaffold/interface/genesis/spatial/boards/inventory.json' with {type: 'json'}

const here = import.meta.dirname, target = join(here, 'WorldTree.local.html'), text = name => readFileSync(join(here, name), 'utf8').replaceAll('\r', '')
const genesis = resolve(here, '..', 'scaffold', 'interface', 'genesis').replaceAll('\\', '/')
const arenaDir = resolve(genesis, 'arena').replaceAll('\\', '/')
const hauntRepoRoot = resolve(process.env.HAUNT_REPO_ROOT || 'C:/AR-Party-Horror').replaceAll('\\', '/')
const hauntNativeRoot = resolve(process.env.HAUNT_NATIVE_ROOT || 'C:/haunt-work/native-urp').replaceAll('\\', '/')
const hauntBadgeRoot = resolve(process.env.HAUNT_BADGE_ROOT || 'D:/Repos/haunt-badge').replaceAll('\\', '/')
const hauntMinotaurDir = resolve(hauntRepoRoot, 'gameplay-dev/minotaur').replaceAll('\\', '/')
const hauntSandboxDir = resolve(hauntRepoRoot, 'gameplay-dev/minotaur-scene/sandbox').replaceAll('\\', '/')
const hauntUnityResDir = resolve(hauntNativeRoot, 'phone/Assets/Resources').replaceAll('\\', '/')
const hauntBadgeSiteDir = resolve(hauntBadgeRoot, 'site').replaceAll('\\', '/')
const boardsDir = join(here, '..', 'scaffold', 'interface', 'genesis', 'spatial', 'boards')
const coachAssetsDir = process.env.COACH_ASSETS || 'D:/Repos/coach-app/arcade/hold/assets'
const PIXEL_CRITTERS = [
  ['bear', 'bear/Bear/Bear_Run.png'],
  ['boar', 'boar/Boar/Boar_Run.png'],
  ['deer', 'deer/Deer/Deer_Run.png'],
  ['fox', 'fox/Fox/Fox_Run.png'],
  ['rabbit', 'rabbit/Rabbit/Rabbit_Run.png'],
  ['wolf', 'wolf/Wolf/Wolf_Run.png'],
]
function critterPacks() {
  return PIXEL_CRITTERS.flatMap(([id, rel]) => {
    const file = join(coachAssetsDir, rel)
    return existsSync(file) ? [template(`critter-${id}`, readFileSync(file))] : []
  })
}
// Embed the 24 SHA-256-verified character scene boards (only 'local launch' rows; preserves Loki's hold).
function sceneBoards() {
  return GODS.map(god => {
    const records = boardInventory.filter(row => row.god === god && row.group === 'scenes' && row.usage === 'local launch')
    if (records.length !== 1) throw Error(`Missing or duplicate local launch scene board for ${god}`)
    const row = records[0]
    const bytes = verified(join(boardsDir, `${god}_scenes.jpg`), row.sha256)
    if (bytes.length > 750000 || bytes.length !== row.bytes || bytes.readUInt16BE() !== 0xffd8) {
      throw Error(`Malformed scene board for ${god}`)
    }
    return template(`relief-${god}-scenes`, bytes)
  })
}
// Coaches, enemies and adverts of the seven biomes.
const bodiesDir = join(here, '..', 'scaffold/interface/genesis/arena/bodies'), adsDir = join(here, 'src/world/sandbox/ads')
function actorWeights() {
  for (const [key, rig] of Object.entries(rigs.rigs)) {
    const file = key.startsWith('titan-') ? join(bodiesDir,'../monsters',key.slice(6)+'.glb') : join(bodiesDir,key+'.glb')
    verified(file,rig.sha256)
  }
  return template('actor-weights',verified(join(here,'src/world/sandbox/actor-weights.bin'),rigs.sha256))
}
const biomeLife = () => [actorWeights(),template('hands-license', readFileSync(join(bodiesDir, 'player-hands-LICENSE.txt'), 'utf8').replaceAll('\r', '')), ...Object.entries(life.bodies).map(([id, hash]) => template(id, verified(join(bodiesDir, id + '.glb'), hash))), ...Object.entries(life.ads).map(([id, hash]) => template('ad-' + id, verified(join(adsDir, id + '.jpg'), hash)))]
// Gods who only walk in the city of their advert: no seat at the tree, no role. Made by the hive (pipelines/pantheon_3d/make_god.py).
const walkerPacks = () => Object.entries(walkers.packs).map(([file, pin]) => template('god-' + pin.god, verified(join(here, 'src/world/sandbox/walkers', file), pin.sha256)))
const lbfDir = join(here, '..', 'scaffold/interface/genesis/arena/materials')
const lbfAssets = () => [
  template('lbf-materials-license', readFileSync(join(lbfDir, 'NOTICE.md'), 'utf8').replaceAll('\r', '').replaceAll('&', '&amp;').replaceAll('<', '&lt;')),
  ...Object.entries(LBF_TEXTURES).map(([rel, meta]) => template(meta.id, verified(join(lbfDir, rel), meta.sha256))),
]
// The head model is not part of the arena's pins. It goes in only as exactly the file named in face-lock.json; until then Z and X lean.
function goreAssets() {
  const path='src/world/suite/optional/'
  const lock=JSON.parse(text(path+'gore-lock.json'))
  const notice=text(path+'gore-licenses.txt')
  if(createHash('sha256').update(notice).digest('hex')!==lock.notice) throw Error('Verify the gore package notices')
  return [template('optional-gore',verified(join(here,path,'gore-runtime.js.gz'),lock.runtime)),
    template('gore-licenses',notice.replaceAll('&','&amp;').replaceAll('<','&lt;'))]
}
function faceModel() {
  const {sha256} = JSON.parse(text('face-lock.json')), path = process.env.HX_FACE || join(here, 'models', 'face_landmarker.task')
  if (!sha256 || !existsSync(path)) { console.log('No head model: leaning is on Z and X'); return '' }
  return template('mp-face', verified(path, sha256))
}
// Embed the exact Horror Haunt ID card art, foil maps, portrait/character photos, thumbs, and all 30 carabiners.
// Stored as base64 <template> nodes so zero network fetches occur under the strict CSP.
function hauntBadgeAssets() {
  const out = []
  // Blank official Executive Haunt Credentials card templates used by BadgePrint.cs
  // (fall back to haunt-badge/site only if a Unity Badge asset is absent).
  const cardTemplates = ['front.jpg', 'back.jpg', 'front-foil.jpg', 'back-foil.jpg']
  for (const name of cardTemplates) {
    const unityFile = join(hauntUnityResDir, 'Badge', name)
    const fallbackFile = join(hauntBadgeSiteDir, name)
    const file = existsSync(unityFile) ? unityFile : fallbackFile
    if (!existsSync(file)) throw Error(`Missing haunt badge template: ${name}`)
    const id = 'haunt-badge-' + name.replace('.', '-')
    out.push(template(id, readFileSync(file)))
  }
  const photos = ['portrait.jpg', 'character.jpg']
  for (const name of photos) {
    const file = join(hauntBadgeSiteDir, name)
    if (!existsSync(file)) throw Error(`Missing haunt-badge asset: ${file}`)
    const id = 'haunt-badge-' + name.replace('.', '-')
    out.push(template(id, readFileSync(file)))
  }
  const extraUnityAssets = [
    ['haunt-badge-mask-hair', 'Badge/mask-hair.png'],
    ['haunt-badge-mask-head', 'Badge/mask-head.png'],
    ['haunt-badge-mask-skin', 'Badge/mask-skin.png'],
    ['haunt-badge-roboto-regular', 'Badge/Roboto-Regular.ttf'],
    ['haunt-badge-roboto-bold', 'Badge/Roboto-Bold.ttf'],
    ['haunt-badge-form-ring', 'Form/ring.png'],
    ['haunt-badge-form-handwriting', 'Form/Handwriting.ttf'],
  ]
  for (const [id, rel] of extraUnityAssets) {
    const file = join(hauntUnityResDir, rel)
    if (existsSync(file)) out.push(template(id, readFileSync(file)))
  }
  const clipsDir = join(hauntBadgeSiteDir, 'clips')
  if (!existsSync(clipsDir)) throw Error(`Missing haunt-badge clips dir: ${clipsDir}`)
  const thumbs = join(clipsDir, 'thumbs.png')
  if (existsSync(thumbs)) out.push(template('haunt-badge-clips-thumbs', readFileSync(thumbs)))
  const entries = readdirSync(clipsDir).sort()
  for (const name of entries) {
    const m = /^(\d{2}[ab]?)\.(jpg|json)$/.exec(name)
    if (!m) continue
    const [, stem, ext] = m
    const file = join(clipsDir, name)
    if (ext === 'jpg') {
      out.push(template(`haunt-badge-clip-${stem}-jpg`, readFileSync(file)))
    } else {
      const parsed = JSON.parse(readFileSync(file, 'utf8'))
      if (typeof parsed?.glb !== 'string') throw Error(`Malformed clip JSON: ${file}`)
      out.push(template(`haunt-badge-clip-${stem}-glb`, Buffer.from(parsed.glb, 'base64')))
    }
  }
  return out
}
// Virtual module exporting only the needed roster names/IDs from full-roster.json (no 22k lines of prose).
function hauntRosterMetaPlugin() {
  const id = 'virtual:haunt-roster-meta'
  const resolved = '\0' + id
  return {
    name: 'haunt-roster-meta',
    resolveId(source) { return source === id ? resolved : null },
    load(source) {
      if (source !== resolved) return null
      const file = join(hauntSandboxDir, 'content', 'full-roster.json')
      const raw = JSON.parse(readFileSync(file, 'utf8'))
      const meta = {
        version: raw.version,
        headlineCount: raw.headlineCount,
        beliefs: (raw.beliefs || []).map(({id: bid, name}) => ({id: bid, name})),
        professions: (raw.professions || []).map(({id: pid, name}) => ({id: pid, name})),
        itemCount: (raw.items || []).length,
      }
      return `export default ${JSON.stringify(meta)};`
    },
  }
}
// Embed all 12 real MonsterBody triplanar skin textures from Unity Resources/Monsters/.
const HAUNT_SKIN_NAMES = ['bandage', 'char', 'chitin', 'cloth', 'dead', 'flesh', 'fur', 'rust', 'scales', 'slime', 'smoke', 'stone']
function hauntMonsterSkins() {
  const out = []
  for (const name of HAUNT_SKIN_NAMES) {
    const file = join(hauntUnityResDir, 'Monsters', `skin-${name}.jpg`)
    if (existsSync(file)) out.push(template(`haunt-skin-${name}`, readFileSync(file)))
  }
  return out
}
// Embed official pre-rendered CardRig character layers from host/assets/cards/ (26 belief sheets + 105 profession overlays + cards.json).
function hauntCardLayers() {
  const cardsDir = join(hauntRepoRoot, 'host', 'assets', 'cards')
  if (!existsSync(cardsDir)) return []
  const out = []
  const fitFile = join(cardsDir, 'cards.json')
  if (existsSync(fitFile)) out.push(template('haunt-cards-fit-json', readFileSync(fitFile)))
  for (let b = 1; b <= 26; b++) {
    const f = join(cardsDir, `belief-${b}.webp`)
    if (existsSync(f)) out.push(template(`haunt-card-belief-${b}`, readFileSync(f)))
  }
  for (let p = 1; p <= 105; p++) {
    const f = join(cardsDir, `profession-${p}.webp`)
    if (existsSync(f)) out.push(template(`haunt-card-prof-${p}`, readFileSync(f)))
  }
  return out
}
// Embed the 14 exact unmodified JSON files read by transitive sandbox/content/*.cjs loaders,
// and replace Node globals (__dirname, __filename, process.env) ONLY inside HAUNT_REPO_ROOT/gameplay-dev.
const escapeRegExp = s => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
const hauntGameplayPrefixRe = new RegExp(escapeRegExp(resolve(hauntRepoRoot, 'gameplay-dev').replaceAll('\\', '/')).replace(/\\\//g, '[\\\\/]'), 'i')
const HAUNT_SANDBOX_JSONS = [
  'profession-programmer.json',
  'spatial-items.json',
  'item-effects-batch2.json',
  'ward-items.json',
  'crossing-ward-items.json',
  'truth-reveal-items.json',
  'status-cleanse-items.json',
  'garment-ward-items.json',
  'monster-control-items.json',
  'item-effects-data.json',
  'profession-faith-leader.json',
  'profession-tiers-batch3.json',
  'profession-tiers-batch4.json',
  'profession-tiers-batch5.json',
]
function hauntSandboxFilesPlugin() {
  const id = 'virtual:haunt-sandbox-files'
  const resolved = '\0' + id
  return {
    name: 'haunt-sandbox-files',
    resolveId(source) { return source === id ? resolved : null },
    load(source) {
      if (source !== resolved) return null
      const map = {}
      const contentDir = join(hauntSandboxDir, 'content')
      for (const name of HAUNT_SANDBOX_JSONS) {
        const file = join(contentDir, name)
        if (!existsSync(file)) throw Error(`Missing haunt sandbox JSON: ${file}`)
        map[name] = readFileSync(file, 'utf8')
      }
      return `export default ${JSON.stringify(map)};`
    },
    transform(code, fileId) {
      if (!hauntGameplayPrefixRe.test(fileId) || fileId.endsWith('.json')) return null
      const patched = code
        .replace(/\b__dirname\b/g, '"/haunt-sandbox"')
        .replace(/\b__filename\b/g, '"/haunt-sandbox/file.cjs"')
        .replace(/\bprocess\.env\b/g, '({NODE_ENV:"production"})')
        .replace(
          /require\(`\.\/profession-tiers-batch\$\{([^}]+)\}\.json`\)/g,
          'JSON.parse(require("node:fs").readFileSync("profession-tiers-batch"+($1)+".json","utf8"))'
        )
      return patched === code ? null : {code: patched, map: null}
    },
  }
}
async function bundleWorld(vite, entry) {
  const cryptoShim = resolve(here, 'src/world/basement/node-crypto-shim.js').replaceAll('\\', '/')
  const utilShim = resolve(here, 'src/world/basement/node-util-shim.js').replaceAll('\\', '/')
  const fsShim = resolve(here, 'src/world/basement/node-fs-shim.js').replaceAll('\\', '/')
  const pathShim = resolve(here, 'src/world/basement/node-path-shim.js').replaceAll('\\', '/')
  const result = await vite.build({
    configFile: false, envFile: false, root: arenaDir, publicDir: false, logLevel: 'error',
    plugins: [threePlugin(root, genesis + '/vendor/coach-portal/three-headless.mjs'), hauntRosterMetaPlugin(), hauntSandboxFilesPlugin()],
    resolve: {
      alias: [
        {find: 'node:crypto', replacement: cryptoShim},
        {find: 'crypto', replacement: cryptoShim},
        {find: 'node:util', replacement: utilShim},
        {find: 'util', replacement: utilShim},
        {find: 'node:fs', replacement: fsShim},
        {find: 'fs', replacement: fsShim},
        {find: 'node:path', replacement: pathShim},
        {find: 'path', replacement: pathShim},
        {find: '@haunt-minotaur', replacement: hauntMinotaurDir},
        {find: '@haunt-sandbox', replacement: hauntSandboxDir},
        {find: '@haunt-unity-res', replacement: hauntUnityResDir},
        {find: '@haunt-badge', replacement: hauntBadgeSiteDir},
      ],
    },
    build: {
      write: false, minify: true,
      commonjsOptions: {
        include: [/node_modules/, hauntGameplayPrefixRe, /haunt-minotaur/],
        transformMixedEsModules: true,
      },
      lib: {entry, formats: ['iife'], name: 'PantheonArena'},
    },
  })
  const code = [result].flat()[0].output.find(item => item.type === 'chunk').code
  return code
}
pinned('package-lock.json')
const vite = await import(pathToFileURL(cityRequire.resolve('vite')))
const app = await bundleWorld(vite, join(here, 'src/world/main.js')), worker = await bundle(vite, 'forge/worker.mjs')
const html = text('shell.html')
  .replace('/*STYLE*/', () => text('world.css').replace('FONT_DATA', () => FONT().toString('base64')))
  .replace('<!--DATA-->', () => [...licences(), ...goreAssets(), ...lbfAssets(), ...godPacks(), ...sceneBoards(), ...Object.keys(TITANS).map(titanPack), ...critterPacks(), ...biomeLife(), ...walkerPacks(), ...hauntBadgeAssets(), ...hauntMonsterSkins(), ...hauntCardLayers(), handTracking(), faceModel()].join('\n'))
  .replace('/*APP*/', () => (`const forgeWorkerSource=${JSON.stringify(worker)};\n` + app).replace(/<\/script/gi, '<\\/script').replace(/<!--/g, '<\\!--'))
for (const forbidden of [root, hauntRepoRoot, hauntNativeRoot, hauntBadgeRoot]) {
  const norm = forbidden.replaceAll('\\', '/')
  const win = forbidden.replaceAll('/', '\\')
  if (html.includes(norm) || html.includes(win)) throw Error('Build output names a local path: ' + norm)
}
if (process.argv.includes('--check')) { if (readFileSync(target, 'utf8') !== html) throw Error('Rebuild with client/build.mjs') } else writeFileSync(target, html)
console.log('World Tree', target, Buffer.byteLength(html), 'bytes', createHash('sha256').update(html).digest('hex'))
