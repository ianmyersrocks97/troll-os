// Home Room mount for the H1b god slice. A pack is never loaded until admitPack
// accepts it. One slice path is active; rejection, missing/corrupt/oversize
// bytes, absent 3D, or WebGL context loss fall back to the existing room with
// a visible label. No animation loop and no timers.
import {admitPack} from './admit.mjs'
import {reassembleChunks, chunkSource} from './chunks.mjs'
import {createGodSlice} from './god-slice.mjs'
import {probeWebGPU} from './webgpu-probe.mjs'
import lock from './pack-lock.json' with {type: 'json'}

export const FALLBACK_LABEL = 'God slice unavailable · showing existing room'
export const MOUNT_LABEL = 'God slice · admitted pack'
export const LOADING_LABEL = 'God slice · loading pack'

export function packTemplateId(guideId, detail) {
  if (!Object.hasOwn(lock.packs, guideId + '.glb')) return null
  return guideId + (detail === 'Lean' ? '-lean' : '-full')
}

export function templatePackBytes(id, doc = globalThis.document) {
  const text = id ? doc?.getElementById(id)?.content?.textContent : ''
  if (!text) return null
  try {
    const raw = Uint8Array.fromBase64 ? Uint8Array.fromBase64(text) : Uint8Array.from(atob(text), c => c.charCodeAt(0))
    return raw.buffer.slice(raw.byteOffset, raw.byteOffset + raw.byteLength)
  } catch {
    return null
  }
}

function asSource(input) {
  if (input && typeof input[Symbol.asyncIterator] === 'function') return input
  if (input instanceof ArrayBuffer) return chunkSource(input)
  if (ArrayBuffer.isView(input)) return chunkSource(input)
  return null
}

function labelFor(reason) {
  return reason ? `${FALLBACK_LABEL} · ${reason}` : FALLBACK_LABEL
}

export function createGodMount({
  host, labelEl, view, THREE, GLTFLoader,
  createSlice = createGodSlice, log = () => {}, onState = () => {},
} = {}) {
  let current = null, token = 0
  const state = {path: 'fallback', source: 'none', reason: '', label: FALLBACK_LABEL}

  function paintLabel(text, mode) {
    state.label = text
    if (labelEl) {
      labelEl.hidden = false
      labelEl.textContent = text
    }
    if (view) view.dataset.godSlice = mode
    onState(state)
  }

  function dropSlice() {
    current?.dispose()
    current = null
    host?.replaceChildren()
    if (host) {
      host.hidden = true
      host.dataset.path = 'fallback'
    }
  }

  function showFallback(reason) {
    dropSlice()
    state.path = 'fallback'
    state.source = 'fallback'
    state.reason = reason || 'pack unavailable'
    paintLabel(labelFor(state.reason), 'fallback')
    return {...state}
  }

  async function offer(input, wanted) {
    const ticket = ++token
    dropSlice()
    probeWebGPU(globalThis.navigator, log)

    // Bytes that are already here need no transport; size, structure and hash are checked all the same.
    const whole = input instanceof ArrayBuffer ? input : null
    const source = whole ? chunkSource(whole) : asSource(input)
    if (!source) return showFallback('missing pack')
    state.path = 'fallback'
    state.source = 'none'
    paintLabel(LOADING_LABEL, 'loading')

    let bytes
    try {
      bytes = await (whole ?? reassembleChunks(source))
    } catch (error) {
      if (ticket !== token) return {...state}
      return showFallback(String(error?.message ?? error).slice(0, 120))
    }
    if (ticket !== token) return {...state}

    const verdict = admitPack(bytes)
    if (!verdict.ok) return showFallback(verdict.reason)

    let slice
    try {
      slice = await createSlice({
        THREE, GLTFLoader, source: chunkSource(bytes), bytes, wanted, host, log,
        fallbackLabel: FALLBACK_LABEL,
      })
    } catch (error) {
      if (ticket !== token) return {...state}
      return showFallback(String(error?.message ?? error).slice(0, 120))
    }
    if (ticket !== token) {
      slice.dispose()
      return {...state}
    }
    if (slice.source !== 'pack' || slice.path !== 'webgl2') {
      const reason = slice.reason || (slice.path !== 'webgl2' ? '3D unavailable' : 'pack unavailable')
      slice.dispose()
      return showFallback(reason)
    }

    current = slice
    if (host) {
      host.hidden = false
      host.dataset.path = 'webgl2'
    }
    state.path = 'webgl2'
    state.source = 'pack'
    state.reason = ''
    paintLabel(MOUNT_LABEL, 'pack')

    const canvas = slice.glCanvas
    canvas?.addEventListener?.('webglcontextlost', () => {
      if (current === slice) showFallback('WebGL context lost')
    })
    return {...state}
  }

  function dispose() {
    token++
    dropSlice()
    state.path = 'fallback'
    state.source = 'none'
    state.reason = ''
    if (labelEl) {
      labelEl.hidden = true
      labelEl.textContent = ''
    }
  }

  paintLabel(FALLBACK_LABEL, 'fallback')
  if (host) host.hidden = true

  return {
    offer, dispose,
    get state() { return {...state} },
    get current() { return current },
  }
}
