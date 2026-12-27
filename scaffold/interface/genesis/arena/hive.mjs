// The wire to HIVE: real jobs become fights, tools move the picture. Without a Coordinator nothing here ever speaks.
import {createCoordinatorClient, readCoordinatorMeta} from '../coordinator-client.mjs'
import {GODS, spellById} from './roster.mjs'
import {CATALOG} from './forge/catalog.mjs'

const own = (o, k) => Object.hasOwn(o, k), god = v => GODS.includes(v), text = v => typeof v === 'string' && v.length <= 80 && !/[\p{Cc}]/u.test(v)
export const SCENES = Object.freeze(['live_sandbox', 'freeze_frame_stills', 'gearing_up', 'transition', 'victory_present'])
export const TOOL_FORMS = Object.freeze(['avatar', 'bench', 'anvil', 'lens', 'buckler', 'fork', 'wheel', 'hammer', 'orb'])
const point = v => Array.isArray(v) && v.length === 3 && v.every(n => Number.isFinite(n) && Math.abs(n) <= 200)
// The six tools of the plan. The server checks them too; the page does not take its word for it.
export const TOOLS = Object.freeze({
  'pantheon.set_scene_state': {need: {state: v => SCENES.includes(v)}, may: {god}},
  'pantheon.play_victory_present': {need: {label: text}, may: {god}},
  'pantheon.queue_world_build': {need: {item: v => CATALOG.some(c => c.id === v)}, may: {count: v => Number.isInteger(v) && v >= 1 && v <= 5, overnight: v => typeof v === 'boolean'}},
  'pantheon.genie_morph': {need: {form: v => TOOL_FORMS.includes(v)}, may: {}},
  'pantheon.cast_spell': {need: {spell: v => typeof v === 'string' && !!spellById(v)}, may: {at: point}},
  'pantheon.reset_arena': {need: {}, may: {}},
})
export function checkCall(tool, args = {}) {
  if (typeof tool !== 'string' || !own(TOOLS, tool)) throw Error('Unknown arena tool')
  if (!args || typeof args !== 'object' || Array.isArray(args)) throw Error('Arguments must be an object')
  const {need, may} = TOOLS[tool], all = {...need, ...may}
  for (const k of Object.keys(args)) if (!own(all, k)) throw Error(`${tool} takes no ${k}`)
  for (const k of Object.keys(need)) if (!own(args, k)) throw Error(`${tool} needs ${k}`)
  for (const [k, v] of Object.entries(args)) if (!all[k](v)) throw Error(`${tool}: ${k} is not allowed`)
  return {tool, args: {...args}}
}

const DONE = new Set(['done', 'completed', 'complete', 'ready', 'finished']), LOST = new Set(['failed', 'revoked', 'error', 'cancelled', 'stopped'])
/** What changed for one job since we last heard of it: 'start' | 'progress' | 'done' | 'lost' | null. */
export function createJobWatch() {
  const known = new Map()
  return task => {
    const id = task?.id ?? task?.task_id, state = String(task?.run?.state ?? task?.state ?? '')
    if (id === undefined || !state) return null
    const was = known.get(id)
    known.set(id, state)
    if (known.size > 400) known.delete(known.keys().next().value)
    const items = [task.run?.items, task.items].find(Array.isArray) ?? [], done = items.filter(i => DONE.has(i?.state ?? i?.status)).length
    const job = {id: String(id), text: String(task.goal ?? task.title ?? task.kind ?? 'A job').slice(0, 80), kind: String(task.kind ?? ''), progress: items.length ? done / items.length : null}
    if (state === 'running') return {...job, what: was === 'running' ? 'progress' : 'start'}
    // A job that had already ended before this page opened is history, not news.
    if (was === 'running' && DONE.has(state)) return {...job, what: 'done'}
    if (was === 'running' && LOST.has(state)) return {...job, what: 'lost', reason: state}
    return null
  }
}

export function connectHive({onJob, onTool, onStop, onLink, onSpeechRevoked = () => {}}) {
  const client = createCoordinatorClient(), meta = readCoordinatorMeta(), watch = createJobWatch()
  if (!client.isLive() || !meta) return {live: false, close() {}, gpu: async () => null, chant: async () => { throw Error('Voice needs the Coordinator') }, stop: async () => {}}
  async function call(path, body, signal) {
    const r = await fetch(meta.baseUrl + path, {method: body ? 'POST' : 'GET', cache: 'no-store', signal, redirect: 'error', headers: {'X-HG-Token': meta.token, ...(body ? {'Content-Type': 'application/json'} : {})}, body: body && JSON.stringify(body)})
    const data = await r.json().catch(() => ({}))
    if (!r.ok) throw Error(String(data.detail ?? 'HTTP ' + r.status))
    return data
  }
  const hear = t => { const job = watch(t); if (job) onJob(job) }
  let linked = false
  const link = v => { if (v !== linked) onLink(linked = v) }
  // Also after a break: what ended meanwhile is only told here.
  const list = () => client.listTasks().then(r => { for (const t of Array.isArray(r) ? r : r?.tasks ?? []) hear(t); link(true) }, () => link(false))
  list()
  const retry = setInterval(() => { if (!linked) list() }, 5000)
  const close = client.connectEvents(e => {
    if (e?.type === 'task' && e.task) hear(e.task)
    if (e?.type === 'arena') { try { const {tool, args} = checkCall(e.tool, e.args); onTool(tool, args) } catch (err) { console.warn('Arena tool refused:', err.message) } }
    if (e?.type === 'stop' || e?.type === 'voice' && e.payload?.command === 'stop') onStop()
    if (e?.type === 'profile_changed' || e?.type === 'override' && (e.result?.manual_lock || e.result?.override === 'stop') ||
      e?.type === 'biological_state' && e.biological_state?.manual_lock || e?.type === 'voice' &&
      (e.payload?.mic_enabled === false || ['mic_off', 'manual_lock'].includes(e.payload?.state))) onSpeechRevoked()
  }, {reconnectMs: 3000, onError: () => { onSpeechRevoked(); link(false) }})
  return {live: true, close() { clearInterval(retry); close() }, gpu: () => call('/api/arena/gpu'),
    speechHealth: signal => call('/api/health', undefined, signal),
    chant: (body, signal) => call('/api/arena/chant', body, signal), stop: () => client.stopNow()}
}
