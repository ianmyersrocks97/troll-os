// H1b transport seam. The kiosk host (WebKit's JS-call API has no ArrayBuffer argument) hands a pack to
// the page as bounded base64 chunks. This module only consumes an async source; it knows nothing about
// the host. A source is any async iterable of {seq,total,b64}. No fetch, no network.
export const CHUNK_CHARS = 65536          // largest accepted b64 text per chunk
export const PACK_BYTE_LIMIT = 4 * 1024 * 1024
export const CHUNK_COUNT_LIMIT = 1024    // 4 MiB / 1024 = 4 KiB minimum average chunk; stops million-chunk floods
const B64 = /^[A-Za-z0-9+/]*={0,2}$/

function bad(message) {
  return new Error(`pack transport: ${message}`)
}

export async function reassembleChunks(source, {maxBytes = PACK_BYTE_LIMIT, maxChunkChars = CHUNK_CHARS, maxChunks = CHUNK_COUNT_LIMIT} = {}) {
  if (!source || typeof source[Symbol.asyncIterator] !== 'function') throw bad('no chunk source')
  const parts = []
  let total = null, bytes = 0, seq = 0
  for await (const chunk of source) {
    const b64 = chunk?.b64
    if (typeof b64 !== 'string' || b64.length === 0 || b64.length > maxChunkChars) throw bad('chunk size out of bounds')
    if (b64.length % 4 !== 0 || !B64.test(b64)) throw bad('malformed base64')
    if (chunk.seq !== seq) throw bad('chunk out of order or duplicated')
    if (!Number.isInteger(chunk.total) || chunk.total < 1) throw bad('bad chunk count')
    if (chunk.total > maxChunks) throw bad(`chunk count over limit (${maxChunks})`)
    if (total !== null && chunk.total !== total) throw bad('chunk count changed')
    total = chunk.total
    if (seq > 0 && parts[seq - 1].padded) throw bad('data after padded chunk')
    const raw = Uint8Array.from(atob(b64), c => c.charCodeAt(0))
    bytes += raw.length
    if (bytes > maxBytes) throw bad('pack exceeds byte limit')
    parts.push({raw, padded: b64.endsWith('=')})
    if (++seq > total) throw bad('more chunks than announced')
  }
  if (total === null || seq !== total) throw bad('incomplete pack')
  const out = new Uint8Array(bytes)
  let at = 0
  for (const {raw} of parts) { out.set(raw, at); at += raw.length }
  return out.buffer
}

// Test and tooling helper: split bytes into the same shape a host would send.
export async function* chunkSource(bytes, size = 6 * 1024) {
  size = Math.max(3, size - size % 3)   // only the last chunk may carry base64 padding
  const view = bytes instanceof ArrayBuffer ? new Uint8Array(bytes) : bytes
  const total = Math.max(1, Math.ceil(view.length / size))
  for (let i = 0; i < total; i++) {
    const slice = view.subarray(i * size, (i + 1) * size)
    let text = ''
    for (let j = 0; j < slice.length; j += 8192) text += String.fromCharCode(...slice.subarray(j, j + 8192))
    yield {seq: i, total, b64: btoa(text)}
  }
}
