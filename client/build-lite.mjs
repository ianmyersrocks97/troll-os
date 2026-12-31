// Builds WorldTree.lite.html: stripped-down zero-WebGL CPU-only 2.5D / 2D laptop bundle.
// Usage: CITY_ROOT=D:/hive-work/city-pin-b42edd3 node client/build-lite.mjs [--check]
import {createHash} from 'node:crypto'
import {readFileSync, writeFileSync} from 'node:fs'
import {join, resolve} from 'node:path'
import {pathToFileURL} from 'node:url'
import {cityRequire, pinned} from '../scaffold/interface/grid05a/build.mjs'
import {FONT} from '../scaffold/interface/genesis/arena/build-arena.mjs'

const here = import.meta.dirname
const target = join(here, 'WorldTree.lite.html')
const root = resolve(process.env.CITY_ROOT || 'C:/Repos/hexgenie-city').replaceAll('\\', '/')
const text = name => readFileSync(join(here, name), 'utf8').replaceAll('\r', '')

// Keep JetBrains Mono inline? Wait: full TTF font is ~180KB (base64 ~240KB).
// Strip font-face bloat if size budget matters — or keep monospace fallback when HG_LITE_NO_FONT=1.
const useFont = process.env.HG_LITE_NO_FONT !== '1'
const fontCss = useFont
  ? FONT().toString('base64')
  : ''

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
    lib: {entry: join(here, 'src/world/lite-main.js'), formats: ['iife'], name: 'WorldTreeLite'},
  },
})
const code = [result].flat()[0].output.find(item => item.type === 'chunk').code
if (code.includes(root)) throw Error('Build output names a local path')
if (code.includes('webgl2') || code.includes('WebGLRenderer')) throw Error('Lite build must contain zero WebGL')

let shell = text('lite.html')
if (!useFont) {
  shell = shell.replace(/@font-face\{[^}]+\}\n?/, '')
} else {
  shell = shell.replace('FONT_DATA', () => fontCss)
}
const html = shell.replace('/*APP*/', () => code.replace(/<\/script/gi, '<\\/script').replace(/<!--/g, '<\\!--'))
const bytes = Buffer.byteLength(html)
const hash = createHash('sha256').update(html).digest('hex')
if (bytes > 512 * 1024) throw Error(`WorldTree.lite.html exceeds 512 KB budget: ${bytes}`)

if (process.argv.includes('--check')) {
  const existing = readFileSync(target, 'utf8').replaceAll('\r\n', '\n')
  if (existing !== html.replaceAll('\r\n', '\n')) throw Error('Rebuild with node client/build-lite.mjs')
} else {
  writeFileSync(target, html)
}
console.log('WorldTree.lite.html', target, bytes, 'bytes', hash)
