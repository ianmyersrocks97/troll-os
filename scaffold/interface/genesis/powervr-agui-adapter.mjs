// Charter: v4 §4 3.5, 5.2, B14, X28, 3B offline (HANDSFREE_LEVEL = H0, DATA_CLASS_MAX = P1).
// Additive PowerVR WebGL guardrail, context recovery, visibility/reduced-motion pacer,
// and pinned AG-UI 1.0 client state reducer (strictly <= 7 Orb states).

export const AGUI_PROTOCOL = 'ag-ui/1.0'

// B14 invariant: strictly at most seven Orb states.
export const ORB_STATES = Object.freeze([
  'idle',
  'listening',
  'thinking',
  'working',
  'needs-you',
  'blocked',
  'terminal',
])

const ORB_STATE_SET = new Set(ORB_STATES)
const POWERVR_RE = /powervr|dxt-48-1536|imagination/i
const VALID_TERMINAL_OUTCOMES = new Set(['done', 'error'])

/**
 * Detect PowerVR / Imagination GPUs from WebGL UNMASKED_RENDERER_WEBGL string
 * and return conservative rendering guardrails.
 */
export function detectGpuGuardrails(unmaskedRenderer) {
  const renderer = typeof unmaskedRenderer === 'string' ? unmaskedRenderer.trim() : ''
  if (!renderer) {
    // Renderer unknown (extension missing / masked): we cannot rule PowerVR out, so stay conservative.
    return Object.freeze({
      isPowerVR: false,
      unknownRenderer: true,
      disableShadowMaps: true,
      disableCopyBufferSubData: true,
      webGpuAllowed: false,
      poseFpsCap: 10,
      renderer,
    })
  }
  const isPowerVR = POWERVR_RE.test(renderer)
  if (isPowerVR) {
    return Object.freeze({
      isPowerVR: true,
      unknownRenderer: false,
      disableShadowMaps: true,
      disableCopyBufferSubData: true,
      webGpuAllowed: false,
      poseFpsCap: 10,
      renderer,
    })
  }
  return Object.freeze({
    isPowerVR: false,
    unknownRenderer: false,
    disableShadowMaps: false,
    disableCopyBufferSubData: false,
    webGpuAllowed: true,
    poseFpsCap: 30,
    renderer,
  })
}

/**
 * Bind WebGL context loss/restoration listeners on a canvas/EventTarget.
 * Always calls event.preventDefault() on webglcontextlost so restoration can succeed.
 * Returns an idempotent unbind() cleanup function.
 */
export function bindContextRecovery(target, {onLost, onRestored} = {}) {
  if (!target || typeof target.addEventListener !== 'function' || typeof target.removeEventListener !== 'function') {
    throw new TypeError('bindContextRecovery requires an EventTarget with addEventListener/removeEventListener')
  }

  let active = true
  const handleLost = event => {
    if (event && typeof event.preventDefault === 'function') {
      event.preventDefault()
    }
    if (typeof onLost === 'function') {
      onLost(event)
    }
  }
  const handleRestored = event => {
    if (typeof onRestored === 'function') {
      onRestored(event)
    }
  }

  target.addEventListener('webglcontextlost', handleLost)
  target.addEventListener('webglcontextrestored', handleRestored)

  return function unbind() {
    if (!active) return
    active = false
    target.removeEventListener('webglcontextlost', handleLost)
    target.removeEventListener('webglcontextrestored', handleRestored)
  }
}

/**
 * Create a visibility and prefers-reduced-motion pacer.
 * When doc.hidden === true, emits paused: true and maxFps: 0 (zero GPU frames).
 */
export function createVisibilityPacer(doc, onChange, {matchMedia} = {}) {
  const mm = typeof matchMedia === 'function'
    ? matchMedia
    : (typeof globalThis.matchMedia === 'function' ? globalThis.matchMedia.bind(globalThis) : null)

  const mql = mm ? mm('(prefers-reduced-motion: reduce)') : null

  const computeState = () => {
    const hidden = Boolean(doc?.hidden)
    const reducedMotion = Boolean(mql?.matches)
    const paused = hidden
    const maxFps = paused ? 0 : (reducedMotion ? 15 : 60)
    return Object.freeze({hidden, paused, reducedMotion, maxFps})
  }

  let current = computeState()
  let destroyed = false

  const emitIfChanged = () => {
    if (destroyed) return
    const next = computeState()
    if (
      next.hidden !== current.hidden ||
      next.paused !== current.paused ||
      next.reducedMotion !== current.reducedMotion ||
      next.maxFps !== current.maxFps
    ) {
      current = next
      if (typeof onChange === 'function') {
        onChange(current)
      }
    }
  }

  if (doc && typeof doc.addEventListener === 'function') {
    doc.addEventListener('visibilitychange', emitIfChanged)
  }
  if (mql) {
    if (typeof mql.addEventListener === 'function') {
      mql.addEventListener('change', emitIfChanged)
    } else if (typeof mql.addListener === 'function') {
      mql.addListener(emitIfChanged)
    }
  }

  return {
    getState() {
      return current
    },
    destroy() {
      if (destroyed) return
      destroyed = true
      if (doc && typeof doc.removeEventListener === 'function') {
        doc.removeEventListener('visibilitychange', emitIfChanged)
      }
      if (mql) {
        if (typeof mql.removeEventListener === 'function') {
          mql.removeEventListener('change', emitIfChanged)
        } else if (typeof mql.removeListener === 'function') {
          mql.removeListener(emitIfChanged)
        }
      }
    },
  }
}

export function createInitialAgUiState() {
  return Object.freeze({
    protocol: AGUI_PROTOCOL,
    seq: 0,
    orbState: 'idle',
    outcome: null,
    lastEventType: null,
    tsUtc: null,
    payload: null,
    resyncCount: 0,
    applied: true,
    ignoredReason: null,
  })
}

function ignoreEvent(base, reason) {
  return Object.freeze({
    ...base,
    applied: false,
    ignoredReason: reason,
  })
}

/**
 * Pure AG-UI 1.0 reducer:
 * - Validates protocol === 'ag-ui/1.0'
 * - Validates non-negative integer seq
 * - Enforces ORB_STATES (<= 7 states) and terminal outcome invariant
 * - Handles STATE_SNAPSHOT resync authoritatively (rejects snapshots older than current seq)
 * - Ignores stale / duplicate / out-of-order seq on incremental events
 */
export function applyAgUiEvent(state, event) {
  const base = state && typeof state === 'object'
    ? {
      protocol: AGUI_PROTOCOL,
      seq: Number.isInteger(state.seq) && state.seq >= 0 ? state.seq : 0,
      orbState: ORB_STATE_SET.has(state.orbState) ? state.orbState : 'idle',
      outcome: state.outcome ?? null,
      lastEventType: state.lastEventType ?? null,
      tsUtc: state.tsUtc ?? null,
      payload: state.payload ?? null,
      resyncCount: Number.isInteger(state.resyncCount) ? state.resyncCount : 0,
    }
    : createInitialAgUiState()

  if (!event || typeof event !== 'object') {
    return ignoreEvent(base, 'invalid_event')
  }
  if (event.protocol !== AGUI_PROTOCOL) {
    return ignoreEvent(base, 'invalid_protocol')
  }
  if (!Number.isInteger(event.seq) || event.seq < 0) {
    return ignoreEvent(base, 'invalid_seq')
  }
  if (typeof event.type !== 'string' || !event.type.trim()) {
    return ignoreEvent(base, 'invalid_type')
  }

  const orbState = event.orb_state ?? event.orbState
  if (typeof orbState !== 'string' || !ORB_STATE_SET.has(orbState)) {
    return ignoreEvent(base, 'invalid_orb_state')
  }

  const outcome = event.outcome === undefined ? null : event.outcome
  if (orbState === 'terminal') {
    if (!VALID_TERMINAL_OUTCOMES.has(outcome)) {
      return ignoreEvent(base, 'invalid_terminal_outcome')
    }
  } else if (outcome !== null) {
    return ignoreEvent(base, 'unexpected_outcome')
  }

  const isSnapshot = event.type === 'STATE_SNAPSHOT'
  if (!isSnapshot && event.seq <= base.seq) {
    return ignoreEvent(base, 'stale_seq')
  }
  // A snapshot may re-sync at the same seq, but must never roll the client back to an older one.
  if (isSnapshot && event.seq < base.seq) {
    return ignoreEvent(base, 'stale_snapshot')
  }

  return Object.freeze({
    protocol: AGUI_PROTOCOL,
    seq: event.seq,
    orbState,
    outcome,
    lastEventType: event.type,
    tsUtc: typeof event.ts_utc === 'string' ? event.ts_utc : (event.tsUtc ?? null),
    payload: event.payload ?? null,
    resyncCount: isSnapshot ? base.resyncCount + 1 : base.resyncCount,
    applied: true,
    ignoredReason: null,
  })
}

/**
 * Live AG-UI 1.0 SSE stream consumer (seam C2):
 * - Completely dormant when !coordinator?.isLive?.() (zero snapshot/SSE calls).
 * - Bootstraps from /api/agui/snapshot, then subscribes via connectAgUiEvents
 *   with dynamic lastSeq: () => state.seq for reconnect catch-up.
 * - Idempotent close(), zero leaked timers, safe against post-close async resolution.
 */
export function connectAgUiStream(
  coordinator,
  {onState, onError, initialState, reconnectMs = 0} = {}
) {
  let state = initialState && typeof initialState === 'object'
    ? Object.freeze({
      ...createInitialAgUiState(),
      ...initialState,
    })
    : createInitialAgUiState()
  let closed = false
  let unsubscribe = null

  function apply(event) {
    if (closed) {
      return Object.freeze({
        ...state,
        applied: false,
        ignoredReason: 'closed',
      })
    }
    const next = applyAgUiEvent(state, event)
    if (next.applied) {
      state = next
      if (typeof onState === 'function') {
        onState(state, event)
      }
    }
    return next
  }

  function close() {
    if (closed) return
    closed = true
    const unsub = unsubscribe
    unsubscribe = null
    if (typeof unsub === 'function') {
      try {
        unsub()
      } catch {}
    }
  }

  if (!coordinator?.isLive?.()) {
    return {
      getState: () => state,
      apply,
      close,
    }
  }

  function startEvents() {
    if (closed) return
    if (typeof coordinator.connectAgUiEvents !== 'function') return
    try {
      const unsub = coordinator.connectAgUiEvents(
        event => {
          if (closed) return
          apply(event)
        },
        {
          lastSeq: () => state.seq,
          onError: err => {
            if (closed) return
            if (typeof onError === 'function') onError(err)
          },
          reconnectMs,
        }
      )
      if (closed) {
        if (typeof unsub === 'function') {
          try {
            unsub()
          } catch {}
        }
        return
      }
      unsubscribe = typeof unsub === 'function' ? unsub : null
    } catch (err) {
      if (!closed && typeof onError === 'function') {
        onError(err)
      }
    }
  }

  if (typeof coordinator.aguiSnapshot === 'function') {
    let snapPromise
    try {
      snapPromise = Promise.resolve(coordinator.aguiSnapshot())
    } catch (err) {
      snapPromise = Promise.reject(err)
    }
    snapPromise.then(
      snap => {
        if (closed) return
        if (snap) apply(snap)
        startEvents()
      },
      err => {
        if (closed) return
        if (typeof onError === 'function') onError(err)
        startEvents()
      }
    )
  } else {
    startEvents()
  }

  return {
    getState: () => state,
    apply,
    close,
  }
}
