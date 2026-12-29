import { existsSync, lstatSync, mkdirSync, readdirSync, readFileSync, realpathSync, statSync, copyFileSync } from 'node:fs'
import { resolve, join, extname } from 'node:path'
import { pathToFileURL } from 'node:url'

const runtimeRoot = import.meta.dirname
const sandboxRoot = resolve(runtimeRoot, '..')
const assetsDir = resolve(sandboxRoot, 'assets')
const realAssetsRoot = existsSync(assetsDir) ? realpathSync(assetsDir) : assetsDir
const cityRoot = resolve(process.env.CITY_ROOT || 'D:/hive-work/city-pin-b42edd3')
const pinnedThreeEntry = resolve(cityRoot, 'node_modules/three/build/three.module.js')
const pinnedThreeRoot = resolve(cityRoot, 'node_modules/three')

const MIME_TYPES = {
  '.json': 'application/json; charset=utf-8',
  '.glsl': 'text/plain; charset=utf-8',
  '.glb': 'model/gltf-binary',
  '.png': 'image/png',
  '.efkefc': 'application/octet-stream',
  '.wasm': 'application/wasm',
  '.js': 'application/javascript; charset=utf-8',
}

function isInsideDir(realTarget, realRoot) {
  const normRoot = realRoot.replaceAll('\\', '/').replace(/\/+$/, '')
  const normTarget = realTarget.replaceAll('\\', '/')
  return normTarget === normRoot || normTarget.startsWith(normRoot + '/')
}

export function safeResolveAsset(urlPath, baseAssetsDir = assetsDir) {
  const clean = String(urlPath || '').split('?')[0].split('#')[0]
  if (!clean.startsWith('/assets/')) return null
  const rel = clean.slice('/assets/'.length)
  if (!rel || rel.includes('..') || rel.includes('\\') || rel.includes('\0')) return null

  let realBase
  try {
    realBase = realpathSync(baseAssetsDir)
  } catch {
    return null
  }
  const candidate = resolve(realBase, rel)
  if (!isInsideDir(candidate, realBase)) return null

  try {
    const lstat = lstatSync(candidate)
    if (lstat.isSymbolicLink()) return null
    const realCandidate = realpathSync(candidate)
    if (!isInsideDir(realCandidate, realBase)) return null
    const st = statSync(realCandidate)
    if (!st.isFile()) return null
    return realCandidate
  } catch {
    return null
  }
}

function copySafeAssetsTree(srcDir, dstDir, realRoot) {
  mkdirSync(dstDir, { recursive: true })
  for (const entry of readdirSync(srcDir, { withFileTypes: true })) {
    const srcPath = join(srcDir, entry.name)
    const dstPath = join(dstDir, entry.name)
    const lst = lstatSync(srcPath)
    if (lst.isSymbolicLink()) {
      throw new Error(`Refusing to copy symlink or junction inside assets/: ${srcPath}`)
    }
    const realSrc = realpathSync(srcPath)
    if (!isInsideDir(realSrc, realRoot)) {
      throw new Error(`Refusing to copy path escaping assets/: ${srcPath}`)
    }
    if (lst.isDirectory()) {
      copySafeAssetsTree(srcPath, dstPath, realRoot)
    } else if (lst.isFile()) {
      copyFileSync(realSrc, dstPath)
    }
  }
}

function staticAssetsPlugin() {
  return {
    name: 'hexgenie-static-assets',
    async transformIndexHtml(html) {
      // Preserve zero-network operation. Only include verified files when the
      // offline hand model and its matching WASM are present.
      const entry = resolve(sandboxRoot,'../scaffold/interface/genesis/arena/build-arena.mjs')
      if (!existsSync(entry)) return html
      const {handTracking} = await import(/* @vite-ignore */ pathToFileURL(entry).href)
      const assets = handTracking({pose:false})
      const fontLicense = readFileSync(join(cityRoot,'src/renderer/atlas-OFL.txt'),'utf8')
      return html.replace('</body>', () => assets + '<template id="type-license">' + fontLicense + '</template></body>')
    },
    configureServer(server) {
      server.middlewares.use((req, res, next) => {
        if (!req.url || !req.url.startsWith('/assets/')) return next()
        const target = safeResolveAsset(req.url, assetsDir)
        if (!target) {
          res.statusCode = 404
          res.setHeader('Content-Type', 'application/json; charset=utf-8')
          res.end(JSON.stringify({ error: 'asset_not_found', path: req.url }))
          return
        }
        const ext = extname(target).toLowerCase()
        res.statusCode = 200
        res.setHeader('Content-Type', MIME_TYPES[ext] || 'application/octet-stream')
        res.setHeader('Cache-Control', 'no-cache')
        res.end(readFileSync(target))
      })
    },
    closeBundle() {
      const distAssets = join(runtimeRoot, 'dist', 'assets')
      if (existsSync(assetsDir)) {
        copySafeAssetsTree(assetsDir, distAssets, realAssetsRoot)
      }
    },
  }
}

const aliases = []
if (existsSync(pinnedThreeEntry)) {
  aliases.push(
    { find: /^three\/examples\/jsm\/(.*)$/, replacement: resolve(pinnedThreeRoot, 'examples/jsm/$1') },
    { find: /^three\/addons\/(.*)$/, replacement: resolve(pinnedThreeRoot, 'examples/jsm/$1') },
    { find: /^three$/, replacement: pinnedThreeEntry },
  )
}

export default {
  root: runtimeRoot,
  base: './',
  plugins: [staticAssetsPlugin()],
  resolve: {
    alias: aliases,
  },
  server: {
    host: '127.0.0.1',
    fs: {allow:[runtimeRoot, pinnedThreeRoot, resolve(sandboxRoot, '../client/src/world/suite'), resolve(sandboxRoot, '../client/src/input')]},
    port: 5179,
    strictPort: false,
  },
  preview: {
    host: '127.0.0.1',
    port: 4179,
    strictPort: false,
  },
  build: {
    outDir: 'dist',
    emptyOutDir: true,
    target: 'es2022',
  },
}
