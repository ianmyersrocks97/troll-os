import { existsSync } from 'node:fs'
import { createRequire } from 'node:module'
import { resolve } from 'node:path'
import { spawnSync } from 'node:child_process'

const runtimeRoot = resolve(import.meta.dirname, '..')
const cityRoot = resolve(process.env.CITY_ROOT || 'D:/hive-work/city-pin-b42edd3')

function resolveVitestCli() {
  const candidates = [
    resolve(runtimeRoot, 'node_modules/vitest/vitest.mjs'),
    resolve(cityRoot, 'node_modules/vitest/vitest.mjs'),
  ]
  for (const candidate of candidates) {
    if (existsSync(candidate)) return candidate
  }
  const req = createRequire(resolve(cityRoot, 'package.json'))
  return req.resolve('vitest/vitest.mjs')
}

const cli = resolveVitestCli()
const extraArgs = process.argv.slice(2)
const res = spawnSync(
  process.execPath,
  [cli, 'run', '--config', resolve(runtimeRoot, 'vite.config.js'), ...extraArgs],
  { cwd: runtimeRoot, stdio: 'inherit', env: { ...process.env, CITY_ROOT: cityRoot } },
)
process.exit(res.status ?? 1)
