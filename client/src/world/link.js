// The wire to services/telemetry_daemon.py. Without it the page works; it then knows nothing about the card and says so.
import {readCoordinatorMeta} from '../../../scaffold/interface/genesis/coordinator-client.mjs'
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
  const settle = (type, value) => { const i = asked.findIndex(a => a.type === type); if (i >= 0) asked.splice(i, 1)[0].done(value) }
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
  async function dial() {
    if (closed || !canConnect || dialing || typeof WS !== 'function') return
    dialing = true
    try {
      if (!meta?.token) await refreshMeta()
      if (closed) return
      const url = buildTelemetryWsUrl({location, coordinatorMeta: coord, telemetryMeta: meta})
      if (!url) { schedule(); return }
      const s = socket = new WS(url)
      s.onopen = () => { wait = 1000; onOpen(true) }
      s.onmessage = e => { let m; try { m = JSON.parse(e.data) } catch { return } if (m.type === 'telemetry') { heard = performance.now(); onData(m) } else settle(m.type, m) }
      s.onclose = () => {
        if (s !== socket) return
        meta = null // always refresh session token on reconnect in case the daemon restarted
        heard = 0
        for (const a of asked.splice(0)) a.done({ok: false, error: 'offline'})
        onData(null)
        onOpen(false)
        schedule()
      }
    } finally {
      dialing = false
    }
  }
  // A silent wire is no reading: old numbers must not look like new ones.
  const watch = setInterval(() => { if (heard && performance.now() - heard > 5000) { heard = 0; onData(null) } }, 1000)
  const ask = (type, body) => new Promise(done => {
    if (socket?.readyState !== 1) return done({ok: false, error: 'offline'})
    asked.push({type, done}); socket.send(JSON.stringify(body))
  })
  void dial()
  return {
    get possible() { return canConnect },
    get open() { return socket?.readyState === 1 },
    refreshMeta,
    load: () => ask('world', {type: 'world_load'}),
    save: state => ask('world_saved', {type: 'world_save', state}),
    bots(active) { if (socket?.readyState === 1) socket.send(JSON.stringify({type: 'bots', active})) },
    close() { closed = true; if (timer) { clearTimeout(timer); timer = null } clearInterval(watch); socket?.close() },
  }
}
