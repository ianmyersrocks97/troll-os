// Builds PhoneGenie.local.html: self-contained Single-Genie phone interface (< 350 KB, strict offline CSP).
// Usage: CITY_ROOT=D:/hive-work/city-pin-b42edd3 node scaffold/interface/genesis/build-phone.mjs [--check]
import {createHash} from 'node:crypto'
import {readFileSync, writeFileSync} from 'node:fs'
import {join, resolve} from 'node:path'
import {pathToFileURL} from 'node:url'
import {cityRequire, pinned} from '../grid05a/build.mjs'
import {FONT} from './arena/build-arena.mjs'

const here = import.meta.dirname
const target = join(here, 'PhoneGenie.local.html')
const root = resolve(process.env.CITY_ROOT || 'C:/Repos/hexgenie-city').replaceAll('\\', '/')
const text = name => readFileSync(join(here, name), 'utf8').replaceAll('\r', '')

pinned('package-lock.json')
const vite = await import(pathToFileURL(cityRequire.resolve('vite')))
const result = await vite.build({
  configFile: false,
  envFile: false,
  root: here,
  publicDir: false,
  logLevel: 'error',
  build: {
    write: false,
    minify: true,
    lib: {entry: join(here, 'phone-genie.mjs'), formats: ['iife'], name: 'PhoneGenie'},
  },
})
const code = [result].flat()[0].output.find(item => item.type === 'chunk').code
if (code.includes(root)) throw Error('Phone build leaks local City path')
if (code.includes('WebGLRenderer') || code.includes('webgl2')) throw Error('Phone build must contain zero WebGL')

const css = `@font-face{font-family:Glyph;src:url(data:font/ttf;base64,${FONT().toString('base64')});font-weight:100 900}\n` + text('phone-genie.css')
const html = text('phone-shell.html')
  .replace('/*STYLE*/', () => css)
  .replace('/*APP*/', () => code.replace(/<\/script/gi, '<\\/script').replace(/<!--/g, '<\\!--'))

const bytes = Buffer.byteLength(html)
const hash = createHash('sha256').update(html).digest('hex')
if (bytes > 512 * 1024) throw Error(`PhoneGenie.local.html exceeds 512 KB budget: ${bytes}`)

if (process.argv.includes('--check')) {
  const existing = readFileSync(target, 'utf8')
  if (existing !== html) throw Error('Rebuild with node scaffold/interface/genesis/build-phone.mjs')
} else {
  writeFileSync(target, html)
}
console.log('PhoneGenie.local.html', target, bytes, 'bytes', hash)
