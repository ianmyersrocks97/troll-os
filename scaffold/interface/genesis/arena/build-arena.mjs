// Builds Arena.local.html: one file, nothing fetched. Same pins as the Home Room (Three.js r187, the god packs, the font).
//   CITY_ROOT=D:/hive-work/city-pin-b42edd3 node arena/build-arena.mjs [--check] [--dev] [--entry=other.mjs --out=page.html]
// Hand tracking goes in when the pinned MediaPipe files are on this PC (HX_MEDIAPIPE); without them the page says so.
import {createHash} from 'node:crypto'
import {existsSync, readFileSync, writeFileSync} from 'node:fs'
import {join, resolve} from 'node:path'
import {pathToFileURL} from 'node:url'
import {cityRequire, pinned} from '../../grid05a/build.mjs'
import {threePlugin} from '../spatial/build-art.mjs'
import lock from '../spatial/pack-lock.json' with {type: 'json'}
import own from './assets-lock.json' with {type: 'json'}
import {GODS} from './roster.mjs'
import {TITANS} from './clips.mjs'

const here = import.meta.dirname.replaceAll('\\', '/'), genesis = resolve(here, '..').replaceAll('\\', '/')
const root = resolve(process.env.CITY_ROOT || 'C:/Repos/hexgenie-city').replaceAll('\\', '/')
const sha = data => createHash('sha256').update(data).digest('hex')
const text = name => readFileSync(join(here, name), 'utf8').replaceAll('\r', '')
function verified(path, hash) {
  const bytes = readFileSync(path)
  if (sha(bytes) !== hash) throw Error('Input changed: ' + path)
  return bytes
}
const template = (id, data) => `<template id="${id}">${typeof data === 'string' ? data : data.toString('base64')}</template>`

async function bundle(vite, entry, dev) {
  const result = await vite.build({
    configFile: false, envFile: false, root: here, publicDir: false, logLevel: 'error',
    plugins: [threePlugin(root, genesis + '/vendor/coach-portal/three-headless.mjs')],
    build: {write: false, minify: !dev, lib: {entry: join(here, entry), formats: ['iife'], name: 'PantheonArena'}},
  })
  const code = [result].flat()[0].output.find(item => item.type === 'chunk').code
  if (code.includes(root)) throw Error('Build output names a local path')
  return code
}
const plain = bytes => bytes.toString().replaceAll('&', '&amp;').replaceAll('<', '&lt;')
function handTracking() {
  const dir = process.env.HX_MEDIAPIPE || 'C:/myr5-work/r119/vendor/mediapipe/0.10.14'
  const model = dir + '/hand_landmarker.task'
  const paths = {'mp-module': dir + '/vision_bundle.mjs', 'mp-loader': dir + '/wasm/vision_wasm_internal.js', 'mp-wasm': dir + '/wasm/vision_wasm_internal.wasm', 'mp-hand': model, 'mp-pose': dir + '/pose_landmarker_lite.task', 'mp-license': join(here, 'mediapipe-LICENSE.txt')}
  if (Object.values(paths).some(p => !existsSync(p))) return ''
  return Object.entries(paths).map(([id, path]) => template(id, id === 'mp-license' ? plain(verified(path, own.mediapipe[id])) : verified(path, own.mediapipe[id]))).join('\n')
}
export async function build({dev = false, entry = 'main.mjs'} = {}) {
  pinned('package-lock.json')
  const vite = await import(pathToFileURL(cityRequire.resolve('vite')))
  const font = verified(process.env.HG_FONT || 'C:/lbf-work/lb016/tools/materials/fonts/JetBrainsMono-Bold.ttf', '5590990c82e097397517f275f430af4546e1c45cff408bde4255dad142479dcb')
  const notice = verified(join(root, 'src/renderer/atlas-OFL.txt'), '3d5fbb2d0e83919c8d9c6aa7a30e9554ef3448b0270f52a7520d49cc9ffa588f').toString().replaceAll('\r', '')
  const license = verified(join(root, 'node_modules/three/LICENSE'), lock.three.files.LICENSE).toString()
  const packs = GODS.map(god => template('god-' + god, verified(join(genesis, 'spatial', god + '-lean.glb'), lock.packs[god + '-lean.glb'].sha256)))
  const titans = Object.keys(TITANS).map(id => template('titan-' + id, verified(join(here, 'monsters', id + '.glb'), own.titans[id])))
  const app = await bundle(vite, entry, dev), worker = await bundle(vite, 'forge/worker.mjs', dev)
  return text('shell.html')
    .replace('/*STYLE*/', () => text('arena.css').replace('FONT_DATA', () => font.toString('base64')))
    .replace('<!--DATA-->', () => [template('font-license', notice.replaceAll('&', '&amp;').replaceAll('<', '&lt;')), template('three-license', license), template('pdollar-license', plain(text('hero-city/README.md').split('### $P')[1])), ...packs, ...titans, handTracking()].join('\n'))
    .replace('/*APP*/', () => (`const forgeWorkerSource=${JSON.stringify(worker)};\n` + app).replace(/<\/script/gi, '<\\/script').replace(/<!--/g, '<\\!--'))
}
if (process.argv[1] === import.meta.filename) {
  const option = name => process.argv.find(a => a.startsWith(`--${name}=`))?.slice(name.length + 3)
  const target = option('out') ?? join(genesis, 'Arena.local.html'), html = await build({dev: process.argv.includes('--dev'), entry: option('entry')})
  if (process.argv.includes('--check')) {
    if (readFileSync(target, 'utf8') !== html) throw Error('Rebuild with arena/build-arena.mjs')
  } else writeFileSync(target, html)
  console.log('Arcane Arena', target, Buffer.byteLength(html), 'bytes', sha(html))
}
