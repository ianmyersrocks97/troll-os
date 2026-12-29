// Builds Arena.local.html: one file, nothing fetched. Same pins as the Home Room (Three.js r187, the god packs, the font).
//   CITY_ROOT=D:/hive-work/city-pin-b42edd3 node arena/build-arena.mjs [--check] [--dev] [--entry=other.mjs --out=page.html]
// Hand tracking goes in when the pinned MediaPipe files are on this PC (HX_MEDIAPIPE); without them the page says so.
import {createHash} from 'node:crypto'
import {existsSync, readFileSync, writeFileSync} from 'node:fs'
import {isAbsolute, join, resolve} from 'node:path'
import {pathToFileURL} from 'node:url'
import {cityRequire, pinned} from '../../grid05a/build.mjs'
import {threePlugin} from '../spatial/build-art.mjs'
import lock from '../spatial/pack-lock.json' with {type: 'json'}
import own from './assets-lock.json' with {type: 'json'}
import {GODS} from './roster.mjs'
import {TITANS} from './clips.mjs'

const here = import.meta.dirname.replaceAll('\\', '/'), genesis = resolve(here, '..').replaceAll('\\', '/')
export const root = resolve(process.env.CITY_ROOT || 'C:/Repos/hexgenie-city').replaceAll('\\', '/')
const sha = data => createHash('sha256').update(data).digest('hex')
const text = name => readFileSync(join(here, name), 'utf8').replaceAll('\r', '')
export function verified(path, hash) {
  const bytes = readFileSync(path)
  if (sha(bytes) !== hash) throw Error('Input changed: ' + path)
  return bytes
}
export const template = (id, data) => `<template id="${id}">${typeof data === 'string' ? data : data.toString('base64')}</template>`

export async function bundle(vite, entry, dev = false) {
  const result = await vite.build({
    configFile: false, envFile: false, root: here, publicDir: false, logLevel: 'error',
    plugins: [threePlugin(root, genesis + '/vendor/coach-portal/three-headless.mjs')],
    build: {write: false, minify: !dev, lib: {entry: isAbsolute(entry) ? entry : join(here, entry), formats: ['iife'], name: 'PantheonArena'}},
  })
  const code = [result].flat()[0].output.find(item => item.type === 'chunk').code
  if (code.includes(root)) throw Error('Build output names a local path')
  return code
}
const plain = bytes => bytes.toString().replaceAll('&', '&amp;').replaceAll('<', '&lt;')
export function handTracking({pose = true} = {}) {
  const dir = process.env.HX_MEDIAPIPE || 'C:/myr5-work/r119/vendor/mediapipe/0.10.14'
  const model = dir + '/hand_landmarker.task'
  const paths = {'mp-module': dir + '/vision_bundle.mjs', 'mp-loader': dir + '/wasm/vision_wasm_internal.js', 'mp-wasm': dir + '/wasm/vision_wasm_internal.wasm', 'mp-hand': model, 'mp-pose': dir + '/pose_landmarker_lite.task', 'mp-license': join(here, 'mediapipe-LICENSE.txt')}
  if (!pose) delete paths['mp-pose']
  if (Object.values(paths).some(p => !existsSync(p))) return ''
  return Object.entries(paths).map(([id, path]) => template(id, id === 'mp-license' ? plain(verified(path, own.mediapipe[id])) : verified(path, own.mediapipe[id]))).join('\n')
}
export const FONT = () => verified(process.env.HG_FONT || 'C:/lbf-work/lb016/tools/materials/fonts/JetBrainsMono-Bold.ttf', '5590990c82e097397517f275f430af4546e1c45cff408bde4255dad142479dcb')
export const licences = () => [template('font-license', verified(join(root, 'src/renderer/atlas-OFL.txt'), '3d5fbb2d0e83919c8d9c6aa7a30e9554ef3448b0270f52a7520d49cc9ffa588f').toString().replaceAll('\r', '').replaceAll('&', '&amp;').replaceAll('<', '&lt;')),
  template('three-license', verified(join(root, 'node_modules/three/LICENSE'), lock.three.files.LICENSE).toString()), template('pdollar-license', plain(text('hero-city/README.md').split('### $P')[1]))]
export const godPacks = () => GODS.map(god => template('god-' + god, verified(join(genesis, 'spatial', god + '-lean.glb'), lock.packs[god + '-lean.glb'].sha256)))
export const titanPack = id => template('titan-' + id, verified(join(here, 'monsters', id + '.glb'), own.titans[id]))
export async function build({dev = false, entry = 'main.mjs'} = {}) {
  pinned('package-lock.json')
  const vite = await import(pathToFileURL(cityRequire.resolve('vite')))
  const app = await bundle(vite, entry, dev), worker = await bundle(vite, 'forge/worker.mjs', dev)
  return text('shell.html')
    .replace('/*STYLE*/', () => text('arena.css').replace('FONT_DATA', () => FONT().toString('base64')))
    .replace('<!--DATA-->', () => [...licences(), ...godPacks(), ...Object.keys(TITANS).map(titanPack), handTracking()].join('\n'))
    .replace('/*APP*/', () => (`const forgeWorkerSource=${JSON.stringify(worker)};\n` + app).replace(/<\/script/gi, '<\\/script').replace(/<!--/g, '<\\!--'))
}
export async function buildHashedAssets({dev = false, entry = 'main.mjs', outDir} = {}) {
  pinned('package-lock.json')
  const {lstatSync, mkdirSync, realpathSync, renameSync, unlinkSync} = await import('node:fs')
  const {randomBytes} = await import('node:crypto')
  const dir = resolve(outDir || join(genesis, 'arena-assets'))
  if (existsSync(dir) && lstatSync(dir).isSymbolicLink()) {
    throw Error('Refusing symlink output directory: ' + dir)
  }
  mkdirSync(dir, {recursive: true})
  if (lstatSync(dir).isSymbolicLink()) {
    throw Error('Refusing symlink output directory: ' + dir)
  }
  const realDir = realpathSync(dir)
  if ((process.platform === 'win32' ? realDir.toLowerCase() : realDir) !== (process.platform === 'win32' ? dir.toLowerCase() : dir)) {
    throw Error('Refusing symlinked ancestor in output directory: ' + dir)
  }
  const writeFileNoSymlink = (outPath, data) => {
    try {
      if (lstatSync(outPath).isSymbolicLink()) throw Error('Refusing symlink output file: ' + outPath)
    } catch (err) {
      if (err?.code !== 'ENOENT') throw err
    }
    const tmp = `${outPath}.${process.pid}.${randomBytes(6).toString('hex')}.tmp`
    try {
      writeFileSync(tmp, data, {flag: 'wx'})
      renameSync(tmp, outPath)
    } catch (err) {
      try { unlinkSync(tmp) } catch {}
      throw err
    }
  }
  const vite = await import(pathToFileURL(cityRequire.resolve('vite')))
  const app = await bundle(vite, entry, dev), worker = await bundle(vite, 'forge/worker.mjs', dev)
  const manifest = {}
  const emit = (bytes, ext, contentType) => {
    const buf = Buffer.isBuffer(bytes) ? bytes : Buffer.from(bytes)
    const digest = sha(buf)
    const filename = digest + ext
    writeFileNoSymlink(join(dir, filename), buf)
    manifest[digest] = {filename, content_type: contentType, bytes: buf.byteLength}
    return digest
  }
  emit(FONT(), '.ttf', 'font/ttf')
  for (const god of GODS) {
    emit(verified(join(genesis, 'spatial', god + '-lean.glb'), lock.packs[god + '-lean.glb'].sha256), '.glb', 'model/gltf-binary')
  }
  for (const id of Object.keys(TITANS)) {
    emit(verified(join(here, 'monsters', id + '.glb'), own.titans[id]), '.glb', 'model/gltf-binary')
  }
  const appDigest = emit(`const forgeWorkerSource=${JSON.stringify(worker)};\n` + app, '.js', 'application/javascript')
  const manifestPath = join(dir, 'arena-assets.manifest.json')
  writeFileNoSymlink(manifestPath, JSON.stringify({schema: 'hexgenie.arena_assets.v1', app_sha256: appDigest, assets: manifest}, null, 2) + '\n')
  return {dir, manifestPath, count: Object.keys(manifest).length, appDigest}
}
if (process.argv[1] === import.meta.filename) {
  const option = name => process.argv.find(a => a.startsWith(`--${name}=`))?.slice(name.length + 3)
  if (process.argv.includes('--hashed-assets')) {
    const out = await buildHashedAssets({dev: process.argv.includes('--dev'), entry: option('entry'), outDir: option('out-dir')})
    console.log('Arcane Arena hashed assets', out.manifestPath, out.count, 'files', out.appDigest)
  } else {
    const target = option('out') ?? join(genesis, 'Arena.local.html'), html = await build({dev: process.argv.includes('--dev'), entry: option('entry')})
    if (process.argv.includes('--check')) {
      if (readFileSync(target, 'utf8') !== html) throw Error('Rebuild with arena/build-arena.mjs')
    } else writeFileSync(target, html)
    console.log('Arcane Arena', target, Buffer.byteLength(html), 'bytes', sha(html))
  }
}
