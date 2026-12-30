// Builds WorldTree.local.html: one file, nothing fetched. Same pinned inputs as the arena.
//   CITY_ROOT=D:/hive-work/city-pin-b42edd3 node client/build.mjs [--check]
import {createHash} from 'node:crypto'
import {existsSync, readFileSync, writeFileSync} from 'node:fs'
import {join} from 'node:path'
import {pathToFileURL} from 'node:url'
import {cityRequire, pinned} from '../scaffold/interface/grid05a/build.mjs'
import {FONT, bundle, godPacks, handTracking, licences, root, template, titanPack, verified} from '../scaffold/interface/genesis/arena/build-arena.mjs'
import {GODS} from '../scaffold/interface/genesis/arena/roster.mjs'
import {TITANS} from '../scaffold/interface/genesis/arena/clips.mjs'
import {LBF_TEXTURES} from '../scaffold/interface/genesis/arena/materials/lbf-shader-pack.mjs'
import rigs from './src/world/sandbox/actor-rigs.json' with {type: 'json'}
import life from './src/world/sandbox/life-lock.json' with {type: 'json'}
import walkers from './src/world/sandbox/walker-lock.json' with {type: 'json'}
import boardInventory from '../scaffold/interface/genesis/spatial/boards/inventory.json' with {type: 'json'}

const here = import.meta.dirname, target = join(here, 'WorldTree.local.html'), text = name => readFileSync(join(here, name), 'utf8').replaceAll('\r', '')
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
pinned('package-lock.json')
const vite = await import(pathToFileURL(cityRequire.resolve('vite')))
const app = await bundle(vite, join(here, 'src/world/main.js')), worker = await bundle(vite, 'forge/worker.mjs')
const html = text('shell.html')
  .replace('/*STYLE*/', () => text('world.css').replace('FONT_DATA', () => FONT().toString('base64')))
  .replace('<!--DATA-->', () => [...licences(), ...goreAssets(), ...lbfAssets(), ...godPacks(), ...sceneBoards(), ...Object.keys(TITANS).map(titanPack), ...critterPacks(), ...biomeLife(), ...walkerPacks(), handTracking(), faceModel()].join('\n'))
  .replace('/*APP*/', () => (`const forgeWorkerSource=${JSON.stringify(worker)};\n` + app).replace(/<\/script/gi, '<\\/script').replace(/<!--/g, '<\\!--'))
if (html.includes(root)) throw Error('Build output names a local path')
if (process.argv.includes('--check')) { if (readFileSync(target, 'utf8') !== html) throw Error('Rebuild with client/build.mjs') } else writeFileSync(target, html)
console.log('World Tree', target, Buffer.byteLength(html), 'bytes', createHash('sha256').update(html).digest('hex'))
