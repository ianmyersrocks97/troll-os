import { existsSync } from 'node:fs'
import { createRequire } from 'node:module'
import { resolve } from 'node:path'
import { pathToFileURL } from 'node:url'

const runtimeRoot = resolve(import.meta.dirname, '..')
const cityRoot = resolve(process.env.CITY_ROOT || 'D:/hive-work/city-pin-b42edd3')
const mode = process.argv[2] || 'dev'

function resolveVitePath() {
  const localReq = createRequire(resolve(runtimeRoot, 'package.json'))
  try {
    return localReq.resolve('vite')
  } catch {
    const pinnedPkg = resolve(cityRoot, 'package.json')
    if (!existsSync(pinnedPkg)) {
      throw new Error(`Vite not found locally and CITY_ROOT missing: ${cityRoot}`)
    }
    const cityReq = createRequire(pinnedPkg)
    return cityReq.resolve('vite')
  }
}

const vite = await import(pathToFileURL(resolveVitePath()).href)
const configFile = resolve(runtimeRoot, 'vite.config.js')

if (mode === 'build') {
  await vite.build({ configFile })
} else if (mode === 'preview') {
  const server = await vite.preview({ configFile })
  server.printUrls()
} else {
  const server = await vite.createServer({ configFile })
  await server.listen()
  server.printUrls()
}
