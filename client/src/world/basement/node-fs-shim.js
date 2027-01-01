// Browser-safe shim for node:fs used by the 11 transitive sandbox/content/*.cjs loaders.
// Reads exact unmodified JSON strings embedded at build time via virtual:haunt-sandbox-files.
import SANDBOX_FILES from 'virtual:haunt-sandbox-files'

export function readFileSync(filePath) {
  const parts = String(filePath || '').split(/[\\/]/)
  const base = parts[parts.length - 1]
  if (Object.hasOwn(SANDBOX_FILES, base)) {
    return SANDBOX_FILES[base]
  }
  const err = new Error(`ENOENT: sandbox file not embedded: ${base}`)
  err.code = 'ENOENT'
  throw err
}

export default { readFileSync }
