// The wire to services/telemetry_daemon.py. Without it the page works; it then knows nothing about the card and says so.
import {readCoordinatorMeta} from '../../../scaffold/interface/genesis/coordinator-client.mjs'

const goreKeys = ['event', 'type', 'position', 'normal', 'force', 'source']
const goreTypes = ['slice', 'gib', 'splatter', 'tear']
const goreSources = ['haunt_ar', 'troll_os']
const maxGoreBytes = 4096
const goreVector = v => Array.isArray(v) && v.length === 3 && v.every(Number.isFinite)
function isGoreEvent(message) {
  return message && typeof message === 'object' && !Array.isArray(message) &&
    Object.keys(message).length === goreKeys.length && goreKeys.every(key => Object.hasOwn(message, key)) &&
    message.event === 'gore_trigger' && goreTypes.includes(message.type) && goreSources.includes(message.source) &&
    goreVector(message.position) && goreVector(message.normal) && message.normal.some(n => n !== 0) &&
    Number.isFinite(message.force) && message.force >= 0 && message.force <= 1024
}
/** Two readings in a row before anything changes, so one spike moves nothing. */
export function createGovernor() {
  let mode = null, next
  return seen => { if (seen === mode) next = undefined; else if (seen === next) { mode = seen; next = undefined } else next = seen; return mode }
}
export function parseTelemetrySession(parsed) {
  if (!parsed || typeof parsed !== 'object' || typeof parsed.token !== 'string' || !parsed.token.length) return null
  const out = {token: parsed.token}
  if (Number.isInteger(parsed.port) && parsed.port >= 1 && parsed.port <= 65535) out.port = parsed.port
  return out
}
export function readTelemetryMeta(doc = globalThis.document) {
  try {
    const raw = doc?.querySelector?.('meta[name="hg-telemetry"]')?.getAttribute?.('content')
    if (!raw) return null
    return parseTelemetrySession(JSON.parse(raw))
  } catch {
    return null
  }
}
export function buildTelemetryWsUrl({location, coordinatorMeta, telemetryMeta}) {
  if (location?.protocol !== 'http:' || !telemetryMeta?.token || typeof telemetryMeta.token !== 'string') return null
  const base = coordinatorMeta
    ? 'ws://127.0.0.1:' + (telemetryMeta.port ?? (location.port === '8765' ? 8766 : 8765))
    : 'ws://' + location.host
  return `${base}/?token=${encodeURIComponent(telemetryMeta.token)}`
}
export function createLink({onData, onOpen, fetchImpl = globalThis.fetch, WS = globalThis.WebSocket, location = globalThis.location, doc = globalThis.document}) {
  const canConnect = location?.protocol === 'http:'
  const coord = readCoordinatorMeta(doc, location)
  let meta = readTelemetryMeta(doc)
  let socket = null, closed = false, wait = 1000, heard = 0, asked = [], timer = null, dialing = false
  const goreListeners = new Set()
  let goreLoopback = false, goreSubscribed = false
  function syncGore() {
    if (closed || !goreLoopback || socket?.readyState !== 1) return
    const want = goreListeners.size > 0
    if (want === goreSubscribed) return
    socket.send(want ? '{"type":"gore_subscribe","source":"troll_os"}' : '{"type":"gore_unsubscribe"}')
    goreSubscribed = want
  }
  const gore = {
    get readyState() { return !closed && goreLoopback && goreSubscribed ? socket.readyState : 3 },
    subscribe(fn) {
      if (closed || typeof fn !== 'function') return () => {}
      const receive = data => fn(data)
      goreListeners.add(receive)
      syncGore()
      return () => { goreListeners.delete(receive); syncGore() }
    },
    send(data) {
      if (gore.readyState !== 1 || typeof data !== 'string' || data.length > maxGoreBytes ||
        new TextEncoder().encode(data).length > maxGoreBytes) return false
      let event
      try { event = JSON.parse(data) } catch { return false }
      if (!isGoreEvent(event) || event.source !== 'troll_os') return false
      socket.send(data)
      return true
    },
  }
  const settle = (type, value) => {
    const i = asked.findIndex(a => a.type === type)
    if (i < 0) return
    const request = asked.splice(i, 1)[0]
    clearTimeout(request.deadline)
    request.done(value)
  }
  const schedule = () => {
    if (closed || !canConnect || timer) return
    const delay = wait
    wait = Math.min(15_000, wait * 1.6)
    timer = setTimeout(() => { timer = null; void dial() }, delay)
  }
  async function refreshMeta() {
    if (!canConnect || typeof fetchImpl !== 'function') return meta
    try {
      if (coord?.baseUrl && coord?.token) {
        const res = await fetchImpl(`${coord.baseUrl}/api/world/telemetry-session`, {
          headers: {'X-HG-Token': coord.token},
          cache: 'no-store',
        })
        if (res?.ok) {
          const data = await res.json()
          meta = parseTelemetrySession(data?.session)
          return meta
        }
      } else {
        const res = await fetchImpl('/session-token', {cache: 'no-store'})
        if (res?.ok) {
          meta = parseTelemetrySession(await res.json())
          return meta
        }
      }
    } catch {
      /* daemon offline or restarting; retry on backoff */
    }
    return null
  }
  // Replies carry no request ID. Once a reply goes missing, never reuse this
  // socket for another save or load. Its close event may arrive much later.
  function retire(s) {
    if (!s || s !== socket) return
    socket = null
    goreLoopback = goreSubscribed = false
    meta = null
    heard = 0
    for (const request of asked.splice(0)) {
      clearTimeout(request.deadline)
      request.done({ok: false, error: 'offline'})
    }
    if (s.readyState < 2) s.close()
    onData(null)
    onOpen(false)
    schedule()
  }
  async function dial() {
    if (closed || !canConnect || dialing || typeof WS !== 'function') return
    dialing = true
    try {
      if (!meta?.token) await refreshMeta()
      if (closed) return
      const url = buildTelemetryWsUrl({location, coordinatorMeta: coord, telemetryMeta: meta})
      if (!url) { schedule(); return }
      const s = socket = new WS(url)
      goreLoopback = /^ws:\/\/(?:127\.0\.0\.1|localhost)(?::\d+)?\//i.test(url)
      s.onopen = () => {
        if (s !== socket || closed) return
        wait = 1000
        syncGore()
        onOpen(true)
      }
      s.onmessage = e => {
        if (s !== socket || closed) return
        let m
        try { m = JSON.parse(e.data) } catch { return }
        if (!m || typeof m !== 'object') return
        if (Object.hasOwn(m, 'event')) {
          if (goreSubscribed && typeof e.data === 'string' && e.data.length <= maxGoreBytes && isGoreEvent(m)) {
            for (const listener of [...goreListeners]) {
              if (!goreListeners.has(listener)) continue
              try { listener(e.data) } catch { /* A subscriber cannot interrupt the socket. */ }
            }
          }
        } else if (m.type === 'telemetry') { heard = performance.now(); onData(m) }
        else settle(m.type, m)
      }
      s.onclose = () => retire(s)
    } finally {
      dialing = false
    }
  }
  // A silent wire is no reading: old numbers must not look like new ones.
  const watch = setInterval(() => { if (heard && performance.now() - heard > 5000) { heard = 0; onData(null) } }, 1000)
  const ask = (type, body) => new Promise(done => {
    const s = socket
    if (closed || s?.readyState !== 1) return done({ok: false, error: 'offline'})
    asked.push({type, done, deadline: setTimeout(() => retire(s), 5000)})
    try { s.send(JSON.stringify(body)) } catch { retire(s) }
  })
  void dial()
  return {
    get possible() { return canConnect },
    get open() { return socket?.readyState === 1 },
    refreshMeta,
    gore,
    load: () => ask('world', {type: 'world_load'}),
    save: state => ask('world_saved', {type: 'world_save', state}),
    bots(active) { if (socket?.readyState === 1) socket.send(JSON.stringify({type: 'bots', active})) },
    close() { closed = true; goreListeners.clear(); if (timer) { clearTimeout(timer); timer = null } clearInterval(watch); retire(socket) },
  }
}
