// Builds WorldTree.local.html: one file, nothing fetched. Same pinned inputs as the arena.
//   CITY_ROOT=D:/hive-work/city-pin-b42edd3 node client/build.mjs [--check]
import {createHash} from 'node:crypto'
import {existsSync, readFileSync, writeFileSync} from 'node:fs'
import {join} from 'node:path'
import {pathToFileURL} from 'node:url'
import {cityRequire, pinned} from '../scaffold/interface/grid05a/build.mjs'
import {FONT, bundle, godPacks, handTracking, licences, root, template, titanPack, verified} from '../scaffold/interface/genesis/arena/build-arena.mjs'

const here = import.meta.dirname, target = join(here, 'WorldTree.local.html'), text = name => readFileSync(join(here, name), 'utf8').replaceAll('\r', '')
// The head model is not part of the arena's pins. It goes in only as exactly the file named in face-lock.json; until then Z and X lean.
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
  .replace('<!--DATA-->', () => [...licences(), ...godPacks(), titanPack('kraken'), handTracking(), faceModel()].join('\n'))
  .replace('/*APP*/', () => (`const forgeWorkerSource=${JSON.stringify(worker)};\n` + app).replace(/<\/script/gi, '<\\/script').replace(/<!--/g, '<\\!--'))
if (html.includes(root)) throw Error('Build output names a local path')
if (process.argv.includes('--check')) { if (readFileSync(target, 'utf8') !== html) throw Error('Rebuild with client/build.mjs') } else writeFileSync(target, html)
console.log('World Tree', target, Buffer.byteLength(html), 'bytes', createHash('sha256').update(html).digest('hex'))
