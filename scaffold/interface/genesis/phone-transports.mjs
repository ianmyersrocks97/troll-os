// Phone Genie transports: offline demo, async Android native bridge, and loopback PC HTTP.

const LOOPBACK_HOSTS = new Set(['127.0.0.1', 'localhost', '::1', '[::1]'])

export const STATUS_LABELS = {
  unpaired: 'Unpaired',
  paired: 'PC Paired',
  local: 'PC Local',
  offline: 'Offline Demo',
  disconnected: 'Disconnected',
  revoked: 'Revoked',
}

function readCoordinatorMeta() {
  try {
    if (location.protocol !== 'http:' || !LOOPBACK_HOSTS.has(location.hostname)) return null
    const raw = document.querySelector('meta[name="hg-coordinator"]')?.getAttribute('content')
    if (!raw) return null
    const parsed = JSON.parse(raw)
    if (!parsed?.baseUrl || !parsed?.token) return null
    const url = new URL(parsed.baseUrl)
    if (url.protocol !== 'http:' || !LOOPBACK_HOSTS.has(url.hostname)) return null
    return {baseUrl: url.origin, token: String(parsed.token)}
  } catch { return null }
}

function makeBridgeError(obj, fallback = 'Bridge error') {
  const err = new Error(obj?.error || obj?.detail || fallback)
  if (obj?.status) err.connStatus = obj.status
  if (obj?.http_code) err.httpCode = obj.http_code
  return err
}

function createOfflineDemoTransport() {
  let seq = 0, stopLatched = false, active = null
  const queue = [], receipts = []
  const classify = text => {
    const t = text.toLowerCase()
    if (/photo|image|crop|inspect|scan/.test(t)) return ['tool-lens', 'lens']
    if (/build|forge|render|apk|mesh/.test(t)) return ['tool-anvil', 'anvil']
    if (/note|doc|draft|write|pdf/.test(t)) return ['tool-desk', 'desk']
    if (/audio|music|song|voice/.test(t)) return ['tool-lyre', 'lyre']
    if (/compare|plan|schedule/.test(t)) return ['tool-scale', 'scale']
    if (/file|vault|backup|save/.test(t)) return ['tool-chest', 'chest']
    return ['tool-bench', 'bench']
  }
  const snap = () => ({
    ok: true, single_body: true, execution_mode: 'offline_demo',
    active_task: active,
    active_form: stopLatched ? 'tool-shield' : active ? active.active_form : 'breathe',
    tool_form: stopLatched ? 'shield' : active ? active.tool_form : 'idle',
    queue_depth: queue.length,
    queued_preview: queue.slice(0, 6).map(t => ({task_id: t.task_id, text: t.text, tool_form: t.tool_form})),
    pending_approval: active && active.state === 'waiting_approval' ? active : null,
    recent_receipts: receipts.slice(0, 5),
    stop_latched: stopLatched, device_id: 'offline-demo', paired_devices_count: 0, hardware_tested: false,
  })
  const promoteNext = () => {
    if (active || !queue.length) return null
    active = queue.shift()
    active.revision += 1
    active.state = active.needs_approval ? 'waiting_approval' : 'active'
    active.active_form = active.needs_approval ? 'tool-orb' : 'tool-' + active.tool_form
    active.progress = active.needs_approval ? 0 : null
    return active
  }
  return {
    mode: 'offline',
    getStatus: () => 'offline',
    async getState() { return snap() },
    async sendCommand(text, _idemp) {
      if (/^\s*(stop|halt)\s*$/i.test(text)) {
        stopLatched = true
        if (active) { active.state = 'stopped'; active.active_form = 'tool-shield'; receipts.unshift({...active}); active = null }
        return {...snap(), disposition: 'stopped'}
      }
      if (stopLatched) throw makeBridgeError({error: 'STOP is latched — resume explicitly after clearing STOP.'})
      const [shapeId, tool] = classify(text)
      const needsAppr = /\b(approve|delete|remove|publish|ship|send)\b/i.test(text)
      const task = {
        task_id: `demo-${++seq}`, effect_id: `eff-${seq}`, revision: 1, text, tool_form: tool,
        active_form: needsAppr ? 'tool-orb' : shapeId,
        state: needsAppr ? 'waiting_approval' : 'active',
        needs_approval: needsAppr, progress: needsAppr ? 0 : null,
      }
      if (!active && !queue.length) { active = task; return {...snap(), disposition: 'active', task} }
      task.state = 'queued'; task.progress = 0
      queue.push(task)
      return {...snap(), disposition: 'queued', queue_position: queue.length, task}
    },
    async approve(taskId, decision, revision) {
      if (stopLatched && (decision === 'approve' || decision === 'complete')) throw makeBridgeError({error: 'STOP is latched — clear stop first.'})
      if (!active || active.task_id !== taskId || active.revision !== revision) throw Error('Task changed — refresh first.')
      if (active.state === 'waiting_approval' && decision === 'complete') throw Error('Approve waiting task before completing.')
      if (active.state === 'active' && decision === 'approve') throw Error('Active task is already approved.')
      active.revision += 1
      if (decision === 'approve') { active.state = 'active'; active.active_form = 'tool-' + active.tool_form; active.progress = null }
      else {
        active.state = decision === 'reject' ? 'rejected' : 'completed'
        active.progress = decision === 'reject' ? 0 : 1
        receipts.unshift({...active}); active = null
        if (!stopLatched) promoteNext()
      }
      return snap()
    },
    async resume() { stopLatched = false; return {...snap(), promoted_task: promoteNext()} },
    async stop() {
      stopLatched = true
      if (active) { active.state = 'stopped'; receipts.unshift({...active}); active = null }
      return snap()
    },
    async pair() { throw Error('Open from your PC Coordinator or Android companion app to pair live.') },
    async unpair() { return {ok: true, status: 'offline'} },
  }
}

function createAndroidTransport(bridge) {
  const pending = new Map()
  let reqSeq = 0, connStatus = 'unpaired'
  try {
    const cfg = typeof bridge.getConfig === 'function' ? JSON.parse(bridge.getConfig()) : null
    connStatus = cfg?.paired ? 'paired' : 'unpaired'
  } catch { connStatus = 'unpaired' }

  globalThis.__genieBridgeResolve = (reqId, rawJson) => {
    const slot = pending.get(reqId)
    if (!slot) return
    pending.delete(reqId); clearTimeout(slot.timer)
    try {
      const obj = typeof rawJson === 'string' ? JSON.parse(rawJson) : rawJson
      if (obj && obj.ok === false) { if (obj.status) connStatus = obj.status; slot.reject(makeBridgeError(obj)) }
      else { connStatus = obj?.status === 'unpaired' ? 'unpaired' : 'paired'; slot.resolve(obj) }
    } catch (e) { connStatus = 'disconnected'; slot.reject(e) }
  }

  const invoke = (op, payload = {}, timeoutMs = 12000) => {
    if (typeof bridge.callAsync === 'function') {
      const reqId = `req-${++reqSeq}`
      return new Promise((resolve, reject) => {
        const timer = setTimeout(() => {
          pending.delete(reqId); connStatus = 'disconnected'
          reject(makeBridgeError({status: 'disconnected', error: 'Coordinator request timed out'}))
        }, timeoutMs)
        pending.set(reqId, {resolve, reject, timer})
        try { bridge.callAsync(reqId, op, JSON.stringify(payload)) }
        catch (e) { pending.delete(reqId); clearTimeout(timer); reject(e) }
      })
    }
    return Promise.resolve().then(() => {
      const raw = op === 'getState' ? bridge.getState()
        : op === 'sendCommand' ? bridge.sendCommand(payload.text, payload.idempotency_key)
          : op === 'approve' ? bridge.approve(payload.task_id, payload.decision, payload.revision, payload.effect_id)
            : op === 'resume' ? bridge.resume()
              : op === 'stop' ? bridge.stop()
                : op === 'pair' ? bridge.pair(JSON.stringify(payload))
                  : bridge.unpair?.() ?? '{"ok":true,"status":"unpaired"}'
      const obj = typeof raw === 'string' ? JSON.parse(raw) : raw
      if (obj && obj.ok === false) { if (obj.status) connStatus = obj.status; throw makeBridgeError(obj) }
      connStatus = op === 'unpair' ? 'unpaired' : 'paired'
      return obj
    })
  }

  return {
    mode: 'android',
    getStatus: () => connStatus,
    getState: () => invoke('getState'),
    sendCommand: (text, idempotency_key) => invoke('sendCommand', {text, idempotency_key}),
    approve: (task_id, decision, revision, effect_id) => invoke('approve', {task_id, decision, revision, effect_id}),
    resume: () => invoke('resume'),
    stop: () => invoke('stop', {}, 9000),
    pair: bundle => invoke('pair', typeof bundle === 'string' ? JSON.parse(bundle) : bundle),
    unpair: () => invoke('unpair'),
  }
}

export function createTransport() {
  const bridge = globalThis.GenieAndroid
  if (bridge && (typeof bridge.callAsync === 'function' || typeof bridge.getState === 'function')) {
    return createAndroidTransport(bridge)
  }
  const meta = readCoordinatorMeta()
  if (meta) {
    let connStatus = 'local'
    const req = async (path, method = 'GET', body) => {
      const headers = {'X-HG-Token': meta.token}
      const init = {method, headers, cache: 'no-store'}
      if (body !== undefined) { headers['Content-Type'] = 'application/json'; init.body = JSON.stringify(body) }
      let res
      try { res = await fetch(meta.baseUrl + path, init) }
      catch (e) { connStatus = 'disconnected'; throw makeBridgeError({status: 'disconnected', error: e.message || 'Disconnected from PC'}) }
      const data = await res.json().catch(() => ({}))
      if (!res.ok) {
        if (res.status === 403 && /revoked|guest|role/i.test(String(data?.detail || ''))) connStatus = 'revoked'
        throw makeBridgeError({status: res.status === 403 ? connStatus : null, http_code: res.status, detail: data?.detail || `HTTP ${res.status}`})
      }
      connStatus = 'local'
      return data
    }
    return {
      mode: 'http',
      getStatus: () => connStatus,
      getState: () => req('/api/v4/phone/state'),
      sendCommand: (text, idemp) => req('/api/v4/phone/command', 'POST', {text, idempotency_key: idemp}),
      approve: (id, decision, rev) => req('/api/v4/phone/approve', 'POST', {task_id: id, decision, revision: rev}),
      resume: () => req('/api/v4/phone/resume', 'POST', {}),
      stop: () => req('/api/v4/phone/stop', 'POST', {}),
      pair: async () => req('/api/v4/phone/pair/start', 'POST', {device_name: 'Phone Browser'}),
      unpair: async () => ({ok: true, status: 'local'}),
    }
  }
  return createOfflineDemoTransport()
}
