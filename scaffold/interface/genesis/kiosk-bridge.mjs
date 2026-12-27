// Page-side kiosk transport. Talks to the isolated-world adapter via DOM events.
// No fetch. The coordinator token never enters the page.

const CALL = 'hg-kiosk-call'
const REPLY = 'hg-kiosk-reply'

// Only fixed, read-only requests retry through a host restart. While the
// ready file is being replaced, the host may return a token or JSON error.
const RETRY_READ = new Set(['disconnect', 'not_ready', 'missing_token', 'stale_token', 'coordinator_error', 'malformed'])

export function canRetryKioskRead(error) { return RETRY_READ.has(error?.code) }

export function hasKioskBridge(doc = globalThis.document) {
  return doc?.documentElement?.getAttribute?.('data-hg-kiosk') === '1'
}

export function createKioskTransport({
  doc = globalThis.document,
  timeoutMs = 8000,
  messageHandlers = globalThis.webkit?.messageHandlers,
} = {}) {
  const pending = new Map()
  let seq = 0
  let live = hasKioskBridge(doc)

  function onReply(ev) {
    let msg
    try { msg = typeof ev.detail === 'string' ? JSON.parse(ev.detail) : ev.detail } catch { return }
    if (!msg || typeof msg.id !== 'string') return
    const wait = pending.get(msg.id)
    if (!wait) return
    pending.delete(msg.id)
    wait(msg)
  }
  const waiting = new Set()
  function onReady() {
    if (!hasKioskBridge(doc)) return
    live = true
    const handlers = [...waiting]
    waiting.clear()
    for (const fn of handlers) fn()
  }
  doc?.addEventListener?.('hg-kiosk-ready', onReady)
  doc?.addEventListener?.(REPLY, onReply)

  function call(payload) {
    if (!hasKioskBridge(doc)) {
      const err = Error('Offline mode: no local HIVE Coordinator')
      err.code = 'disconnect'
      return Promise.reject(err)
    }
    const id = 'k' + (++seq)
    const body = {...payload, id}
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => {
        pending.delete(id)
        live = false
        const err = Error('Offline mode: no local HIVE Coordinator')
        err.code = 'disconnect'
        reject(err)
      }, timeoutMs)
      pending.set(id, msg => {
        clearTimeout(timer)
        if (!msg.ok) {
          const err = Error(msg.error || 'kiosk bridge error')
          err.code = msg.error
          if (msg.error === 'disconnect') live = false
          reject(err)
          return
        }
        live = true
        resolve(msg.result)
      })
      // Prefer the isolated-world adapter. Tests may post through a fake handler
      // after the adapter copies the capability; page code never sees the token.
      if (doc?.dispatchEvent) {
        doc.dispatchEvent(new CustomEvent(CALL, {detail: JSON.stringify(body)}))
      } else if (messageHandlers?.hg?.postMessage) {
        messageHandlers.hg.postMessage(body)
      } else {
        clearTimeout(timer)
        pending.delete(id)
        live = false
        reject(Error('Offline mode: no local HIVE Coordinator'))
      }
    })
  }

  return {
    isLive: () => live && hasKioskBridge(doc),
    whenReady(fn) {
      if (hasKioskBridge(doc)) fn()
      else waiting.add(fn)
      return () => waiting.delete(fn)
    },
    markOffline() { live = false },
    req(path, {method = 'GET', body} = {}) {
      return call({handler: 'hg', method, path, body: body === undefined ? null : body})
    },
    sway(op) {
      return call({handler: 'hgSway', op})
    },
    resync() {
      return call({handler: 'hg', method: 'GET', path: '/api/kiosk/resync', body: null})
    },
    close() {
      doc?.removeEventListener?.('hg-kiosk-ready', onReady)
      doc?.removeEventListener?.(REPLY, onReply)
      waiting.clear()
      pending.clear()
    },
  }
}

export async function kioskReq(kiosk, path, {method = 'GET', body, rawResponse = false} = {}) {
  if (rawResponse) throw Error('kiosk bridge returns JSON only')
  try {
    return await kiosk.req(path, {method, body})
  } catch (err) {
    if (err?.code === 'disconnect' || /Offline mode/.test(String(err?.message || err))) {
      kiosk.markOffline?.()
      throw Object.assign(Error('Offline mode: no local HIVE Coordinator'), {code: 'disconnect'})
    }
    throw err
  }
}

export function pollKiosk(kiosk, fetchOnce, onEvent, {onError, reconnectMs = 0} = {}) {
  let closed = false
  const tick = async () => {
    while (!closed) {
      let event, received = false
      try {
        event = await fetchOnce()
        received = true
      } catch (err) {
        if (closed) break
        const retry = canRetryKioskRead(err)
        if (retry) kiosk.markOffline?.()
        onError?.(err)
        if (!retry) break
      }
      if (received && !closed) {
        try { onEvent(event) } catch (err) { onError?.(err); break }
      }
      if (closed || !(reconnectMs > 0)) break
      await new Promise(r => setTimeout(r, reconnectMs))
    }
  }
  tick()
  return () => { closed = true }
}
