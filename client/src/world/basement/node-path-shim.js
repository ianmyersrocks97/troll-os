// Browser-safe shim for node:path used by transitive Horror Haunt sandbox content loaders.

export function join(...parts) {
  return parts
    .filter(p => typeof p === 'string' && p.length > 0)
    .join('/')
    .replace(/\\/g, '/')
    .replace(/\/+/g, '/')
}

export function basename(p) {
  const parts = String(p || '').split(/[\\/]/)
  return parts[parts.length - 1] || ''
}

export default { join, basename }
