// Builds the single-file H1b test page under the exact CSP string of shell.html (the kiosk bundle header).
import {readFileSync} from 'node:fs'
import {join} from 'node:path'
import {pathToFileURL} from 'node:url'
import {resolve} from 'node:path'
import {cityRequire} from '../../grid05a/build.mjs'
import {threePlugin} from './build-art.mjs'

const here = import.meta.dirname.replaceAll('\\', '/')
export const KIOSK_CSP = /http-equiv="Content-Security-Policy" content="([^"]+)"/.exec(readFileSync(join(here, '../shell.html'), 'utf8'))[1]

export async function buildHarness(root = resolve(process.env.CITY_ROOT || 'C:/Repos/hexgenie-city').replaceAll('\\', '/')) {
  const vite = await import(pathToFileURL(cityRequire.resolve('vite')))
  const stub = join(here, '../vendor/coach-portal/three-headless.mjs')
  const result = await vite.build({
    configFile: false, envFile: false, root: here, publicDir: false, logLevel: 'error',
    plugins: [threePlugin(root, stub)],
    build: {write: false, minify: false, lib: {entry: here + '/h1b-entry.mjs', formats: ['iife'], name: 'H1b'}},
  })
  const code = [result].flat()[0].output.find(i => i.type === 'chunk').code.replace(/<\/script/gi, '<\\/script')
  return `<!doctype html><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="${KIOSK_CSP}">` +
    `<title>h1b</title><body style="margin:0"><div id="host"></div><script>${code}</script>`
}
