// The wire to services/telemetry_daemon.py. Without it the page works; it then knows nothing about the card and says so.
import {readCoordinatorMeta} from '../../../scaffold/interface/genesis/coordinator-client.mjs'
/** Two readings in a row before anything changes, so one spike moves nothing. */
export function createGovernor() {
  let mode = null, next
  return seen => { if (seen === mode) next = undefined; else if (seen === next) { mode = seen; next = undefined } else next = seen; return mode }
}
export function createLink({onData, onOpen}) {
  const here = globalThis.location
  // Served by the daemon: the same address. Served by the Coordinator: the daemon's usual one, or the next if the Coordinator itself sits there. As a file: the daemon would refuse it.
  const url = here?.protocol !== 'http:' ? null : readCoordinatorMeta() ? 'ws://127.0.0.1:' + (here.port === '8765' ? 8766 : 8765) : 'ws://' + here.host
  let socket = null, closed = false, wait = 1000, heard = 0, asked = []
  const settle = (type, value) => { const i = asked.findIndex(a => a.type === type); if (i >= 0) asked.splice(i, 1)[0].done(value) }
  function dial() {
    if (closed || !url) return
    const s = socket = new WebSocket(url)
    s.onopen = () => { wait = 1000; onOpen(true) }
    s.onmessage = e => { let m; try { m = JSON.parse(e.data) } catch { return } if (m.type === 'telemetry') { heard = performance.now(); onData(m) } else settle(m.type, m) }
    s.onclose = () => { if (s !== socket) return; for (const a of asked.splice(0)) a.done({ok: false, error: 'offline'}); onData(null); onOpen(false); if (!closed) setTimeout(dial, wait = Math.min(15_000, wait * 1.6)) }
  }
  // A silent wire is no reading: old numbers must not look like new ones.
  const watch = setInterval(() => { if (heard && performance.now() - heard > 5000) { heard = 0; onData(null) } }, 1000)
  const ask = (type, body) => new Promise(done => {
    if (socket?.readyState !== 1) return done({ok: false, error: 'offline'})
    asked.push({type, done}); socket.send(JSON.stringify(body))
  })
  dial()
  return {get possible() { return !!url }, get open() { return socket?.readyState === 1 }, load: () => ask('world', {type: 'world_load'}), save: state => ask('world_saved', {type: 'world_save', state}),
    bots(active) { if (socket?.readyState === 1) socket.send(JSON.stringify({type: 'bots', active})) }, close() { closed = true; clearInterval(watch); socket?.close() }}
}
