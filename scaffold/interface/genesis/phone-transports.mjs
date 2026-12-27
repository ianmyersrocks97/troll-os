// Phone Genie transports: offline demo, async Android native bridge, and loopback PC HTTP.
// Enforces session-generation fencing, monotonic STOP ordering, and machine error codes.

const LOOPBACK_HOSTS = new Set(['127.0.0.1', 'localhost', '::1', '[::1]'])
const STOP_TEXT_RE = /^\s*(?:stop|halt|emergency\s+stop)\s*[!.?]*\s*$/i
export const isStopText = text => STOP_TEXT_RE.test(String(text || ''))
const isStopCall = (op, payload) => op === 'stop' || (op === 'sendCommand' && isStopText(payload?.text))

export const STATUS_LABELS = {
  unpaired: 'Unpaired',
  paired: 'PC Paired',
  local: 'PC Local',
  offline: 'Offline Demo',
  disconnected: 'Disconnected',
  revoked: 'Revoked',
  forbidden: 'Forbidden',
  auth_error: 'Auth Error',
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
  if (obj?.error_code) err.errorCode = obj.error_code
  if (obj?.http_code) err.httpCode = obj.http_code
  if (obj?.stale) err.stale = true
  return err
}

function statusFromHttp(statusCode, errorCode) {
  if (errorCode === 'device_revoked') return 'revoked'
  if (statusCode === 401) return 'auth_error'
  if (statusCode === 403) return 'forbidden'
  if (statusCode >= 500) return 'disconnected'
  return null
}

function validateBridgePayload(obj, {stopOp = false, httpCode = 0} = {}) {
  if (!obj || typeof obj !== 'object' || Array.isArray(obj)) {
    return {ok: false, status: 'disconnected', error_code: 'invalid_response', http_code: httpCode, error: 'Malformed Coordinator JSON response'}
  }
  if (obj.ok === false) {
    if (obj.status === 'superseded' || obj.status === 'cancelled') {
      return {stale: true, status: 'superseded', error_code: obj.error_code || 'session_changed', error: obj.error || obj.detail || 'Superseded'}
    }
    const status = obj.status || statusFromHttp(httpCode, obj.error_code) || 'disconnected'
    return {ok: false, status, error_code: obj.error_code || 'request_failed', http_code: httpCode || obj.http_code, error: obj.error || obj.detail || 'Coordinator rejected request'}
  }
  if (stopOp) {
    const isPlainObj = v => Boolean(v && typeof v === 'object' && !Array.isArray(v))
    const hasOwn = (o, k) => Object.prototype.hasOwnProperty.call(o, k)
    const errText = v => {
      if (typeof v === 'string') return v.trim()
      if (Array.isArray(v)) return v.length ? errText(v[0]) : ''
      if (isPlainObj(v)) return errText(v.message ?? v.error ?? v.detail ?? JSON.stringify(v))
      return v == null ? '' : String(v)
    }
    const badShape = ['stop_result', 'phone_stop', 'sensors', 'safe_mode'].some(k => hasOwn(obj, k) && obj[k] !== undefined && !isPlainObj(obj[k]))
      || (isPlainObj(obj.stop_result) && ['phone_stop', 'sensors', 'safe_mode'].some(k => hasOwn(obj.stop_result, k) && obj.stop_result[k] !== undefined && !isPlainObj(obj.stop_result[k])))
    const nodes = [obj, obj.phone_stop, obj.stop_result, obj.stop_result?.phone_stop, obj.sensors, obj.stop_result?.sensors, obj.safe_mode, obj.stop_result?.safe_mode].filter(isPlainObj)
    const smNodes = [obj.safe_mode, obj.stop_result?.safe_mode].filter(isPlainObj)
    let firstErr = ''
    const smBad = smNodes.some(sm => ['active', 'night_jobs_paused'].some(k => hasOwn(sm, k) && sm[k] !== undefined && sm[k] !== true))
    const nodeBad = smBad || nodes.some(n => {
      const flagBad = ['ok', 'stop_latched', 'stopped', 'killed'].some(k => hasOwn(n, k) && n[k] !== undefined && n[k] !== true)
        || ['incomplete', 'stop_incomplete'].some(k => hasOwn(n, k) && n[k] !== undefined && n[k] !== false)
        || (hasOwn(n, 'error_code') && n.error_code !== undefined && n.error_code !== null && n.error_code !== '')
      if (flagBad) { firstErr = firstErr || errText(n.error ?? n.errors ?? n.stop_errors ?? n.pause_errors ?? n.drain_errors ?? n.detail); return true }
      if (hasOwn(n, 'error') && n.error !== undefined && n.error !== null && (typeof n.error !== 'string' || n.error.trim().length > 0)) {
        firstErr = firstErr || errText(n.error); return true
      }
      for (const ek of ['errors', 'pause_errors', 'stop_errors', 'drain_errors']) {
        if (hasOwn(n, ek) && n[ek] !== undefined && (!Array.isArray(n[ek]) || n[ek].length > 0)) {
          firstErr = firstErr || errText(n[ek]); return true
        }
      }
      return false
    })
    if (obj.ok !== true || obj.stop_latched !== true || badShape || nodeBad) {
      return {ok: false, status: 'disconnected', error_code: obj.error_code || 'incomplete_stop', http_code: httpCode || obj.http_code, error: errText(obj.detail ?? obj.error) || firstErr || 'Coordinator STOP response did not confirm complete stop_latched'}
    }
  }
  return {valid: true}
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
      if (stopLatched) throw makeBridgeError({error: 'STOP is latched — tap Clear STOP & Resume first.', error_code: 'stop_latched'})
      const [shapeId, tool] = classify(text)
      const needsAppr = /\b(approve|delete|remove|publish|ship|send)\b/i.test(text)
      const task = {
        task_id: `demo-${++seq}`, effect_id: `eff-${seq}`, revision: 1, text, tool_form: tool,
        active_form: needsAppr ? 'tool-orb' : shapeId,
        state: needsAppr ? 'waiting_approval' : 'active',
        needs_approval: needsAppr, progress: needsAppr ? 0 : null,
      }
      if (!active && !queue.length) { active = task; return {...snap(), disposition: 'active', task} }
      task.state = 'queued'; task.progress = 0; queue.push(task)
      return {...snap(), disposition: 'queued', queue_position: queue.length, task}
    },
    async approve(taskId, decision, revision) {
      if (stopLatched && (decision === 'approve' || decision === 'complete')) throw makeBridgeError({error: 'STOP is latched — clear stop first.', error_code: 'stop_latched'})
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
    async resume() { stopLatched = false; const promoted = promoteNext(); return {...snap(), promoted_task: promoted} },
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
  let reqSeq = 0, sessionGen = 0, sessionInFlight = 0, stateEpoch = 0, stopEpoch = 0, stopInFlight = 0, connStatus = 'unpaired'
  try {
    const cfg = typeof bridge.getConfig === 'function' ? JSON.parse(bridge.getConfig()) : null
    connStatus = cfg?.paired ? 'paired' : 'unpaired'
  } catch { connStatus = 'unpaired' }

  const rejectStale = (slot, reason = 'Superseded by newer session or STOP') => {
    slot.reject(makeBridgeError({status: 'superseded', stale: true, error_code: 'session_changed', error: reason}))
  }
  const rejectNonStopPending = reason => {
    for (const [id, slot] of [...pending.entries()]) {
      if (slot.op === 'pair' || slot.op === 'unpair' || slot.stopOp) continue
      clearTimeout(slot.timer); pending.delete(id); rejectStale(slot, reason)
    }
  }
  const rejectPendingPolls = reason => {
    for (const [id, slot] of [...pending.entries()]) {
      if (slot.op !== 'getState') continue
      clearTimeout(slot.timer); pending.delete(id); rejectStale(slot, reason)
    }
  }
  const rejectAllPending = reason => {
    for (const [id, slot] of [...pending.entries()]) {
      if (slot.op === 'pair' || slot.op === 'unpair') sessionInFlight = Math.max(0, sessionInFlight - 1)
      if (slot.stopOp) stopInFlight = Math.max(0, stopInFlight - 1)
      clearTimeout(slot.timer); pending.delete(id); rejectStale(slot, reason)
    }
  }

  globalThis.__genieBridgeResolve = (reqId, rawJson) => {
    const slot = pending.get(reqId)
    if (!slot) return
    pending.delete(reqId); clearTimeout(slot.timer)
    const isSessionOp = slot.op === 'pair' || slot.op === 'unpair'
    if (isSessionOp) sessionInFlight = Math.max(0, sessionInFlight - 1)
    if (slot.stopOp) {
      stopInFlight = Math.max(0, stopInFlight - 1)
      if (slot.gen === sessionGen) {
        stopEpoch += 1; stateEpoch += 1; rejectNonStopPending('Superseded by STOP')
      }
    }
    // Fence callbacks for ALL operations (including pair/unpair) from superseded sessions.
    if (slot.gen !== sessionGen) {
      return rejectStale(slot, 'Callback belonged to superseded session')
    }
    if (!isSessionOp && !slot.stopOp && (slot.stopEpoch !== stopEpoch || stopInFlight > 0)) {
      return rejectStale(slot, 'Mutation or poll superseded by STOP')
    }
    if (slot.op === 'getState' && slot.epoch !== stateEpoch) {
      return rejectStale(slot, 'Poll superseded by newer state')
    }
    try {
      const obj = typeof rawJson === 'string' ? JSON.parse(rawJson) : rawJson
      const check = validateBridgePayload(obj, {stopOp: slot.stopOp, httpCode: Number(obj?.http_code || 0)})
      if (!check.valid) {
        if (check.stale) return rejectStale(slot, check.error)
        if (check.status && (connStatus !== 'unpaired' || slot.op === 'pair')) connStatus = check.status
        return slot.reject(makeBridgeError(check))
      }
      if (slot.op === 'unpair') {
        connStatus = 'unpaired'; stateEpoch += 1; stopEpoch += 1
        return slot.resolve(obj)
      }
      if (slot.op === 'pair') {
        connStatus = 'paired'; stateEpoch += 1; stopEpoch += 1
        return slot.resolve(obj)
      }
      if (!slot.stopOp && (obj?.stop_latched === true || obj?.disposition === 'stopped')) {
        stopEpoch += 1; stateEpoch += 1; rejectNonStopPending('Superseded by STOP')
      } else if (!slot.stopOp && slot.op !== 'getState') {
        stateEpoch += 1; rejectPendingPolls('Superseded by newer mutation')
      }
      if (obj?.status === 'unpaired') connStatus = 'unpaired'
      else if (connStatus !== 'unpaired') connStatus = 'paired'
      slot.resolve(obj)
    } catch (e) {
      if (slot.gen === sessionGen && connStatus !== 'unpaired') connStatus = 'disconnected'
      slot.reject(e instanceof SyntaxError ? makeBridgeError({status: 'disconnected', error_code: 'invalid_response', error: 'Malformed Coordinator JSON response'}) : e)
    }
  }

  const invoke = (op, payload = {}, timeoutMs = 12000) => {
    const mySeq = ++reqSeq
    const stopOp = isStopCall(op, payload)
    const isSessionOp = op === 'pair' || op === 'unpair'
    if (isSessionOp) {
      sessionGen += 1; stateEpoch += 1; stopEpoch += 1
      if (op === 'unpair') connStatus = 'unpaired'
      rejectAllPending('Superseded by newer pair/unpair session')
      sessionInFlight += 1
    } else if (sessionInFlight > 0) {
      return Promise.reject(makeBridgeError({status: 'superseded', stale: true, error_code: 'session_in_flight', error: 'Operation rejected while pair/unpair is in flight'}))
    }
    if (!isSessionOp && !stopOp && stopInFlight > 0) {
      return Promise.reject(makeBridgeError({status: 'superseded', stale: true, error_code: 'stop_in_flight', error: 'Operation rejected while STOP is in flight'}))
    }
    if (stopOp) {
      stopInFlight += 1; stopEpoch += 1; stateEpoch += 1
      rejectNonStopPending('Superseded by STOP')
    }
    const myGen = sessionGen, myEpoch = stateEpoch, myStopEpoch = stopEpoch
    if (typeof bridge.callAsync === 'function') {
      const reqId = `req-${mySeq}`
      return new Promise((resolve, reject) => {
        const timer = setTimeout(() => {
          const slot = pending.get(reqId)
          if (!slot) return
          pending.delete(reqId)
          if (isSessionOp) sessionInFlight = Math.max(0, sessionInFlight - 1)
          if (slot.stopOp) {
            stopInFlight = Math.max(0, stopInFlight - 1)
            if (slot.gen === sessionGen) {
              stopEpoch += 1; stateEpoch += 1; rejectNonStopPending('Superseded by STOP')
            }
          }
          if (slot.gen !== sessionGen || (!isSessionOp && !slot.stopOp && (slot.stopEpoch !== stopEpoch || stopInFlight > 0)) || (slot.op === 'getState' && slot.epoch !== stateEpoch)) return rejectStale(slot)
          if (connStatus !== 'unpaired') connStatus = 'disconnected'
          reject(makeBridgeError({status: 'disconnected', error_code: 'timeout', error: 'Coordinator request timed out'}))
        }, timeoutMs)
        pending.set(reqId, {resolve, reject, timer, op, stopOp, gen: myGen, epoch: myEpoch, stopEpoch: myStopEpoch, seq: mySeq})
        try { bridge.callAsync(reqId, op, JSON.stringify(payload)) }
        catch (e) {
          pending.delete(reqId); clearTimeout(timer)
          if (isSessionOp) sessionInFlight = Math.max(0, sessionInFlight - 1)
          if (stopOp) {
            stopInFlight = Math.max(0, stopInFlight - 1)
            if (myGen === sessionGen) {
              stopEpoch += 1; stateEpoch += 1; rejectNonStopPending('Superseded by STOP')
            }
          }
          reject(e)
        }
      })
    }
    return Promise.resolve().then(() => {
      if (myGen !== sessionGen || (!isSessionOp && !stopOp && (myStopEpoch !== stopEpoch || stopInFlight > 0)) || (op === 'getState' && myEpoch !== stateEpoch)) {
        if (isSessionOp) sessionInFlight = Math.max(0, sessionInFlight - 1)
        if (stopOp) {
          stopInFlight = Math.max(0, stopInFlight - 1)
          if (myGen === sessionGen) {
            stopEpoch += 1; stateEpoch += 1; rejectNonStopPending('Superseded by STOP')
          }
        }
        throw makeBridgeError({status: 'superseded', stale: true, error: 'Session or STOP state changed'})
      }
      let raw
      try {
        raw = op === 'getState' ? bridge.getState()
          : op === 'sendCommand' ? bridge.sendCommand(payload.text, payload.idempotency_key)
            : op === 'approve' ? bridge.approve(payload.task_id, payload.decision, payload.revision, payload.effect_id)
              : op === 'resume' ? bridge.resume()
                : op === 'stop' ? bridge.stop()
                  : op === 'pair' ? bridge.pair(JSON.stringify(payload))
                    : bridge.unpair?.() ?? '{"ok":true,"status":"unpaired"}'
      } catch (e) {
        if (myGen === sessionGen && connStatus !== 'unpaired') connStatus = 'disconnected'
        throw e
      } finally {
        if (isSessionOp) sessionInFlight = Math.max(0, sessionInFlight - 1)
        if (stopOp) {
          stopInFlight = Math.max(0, stopInFlight - 1)
          if (myGen === sessionGen) {
            stopEpoch += 1; stateEpoch += 1; rejectNonStopPending('Superseded by STOP')
          }
        }
      }
      if (myGen !== sessionGen || (!isSessionOp && !stopOp && (myStopEpoch !== stopEpoch || stopInFlight > 0)) || (op === 'getState' && myEpoch !== stateEpoch)) {
        throw makeBridgeError({status: 'superseded', stale: true, error: 'Session or STOP state changed'})
      }
      let obj
      try { obj = typeof raw === 'string' ? JSON.parse(raw) : raw }
      catch {
        if (myGen === sessionGen && connStatus !== 'unpaired') connStatus = 'disconnected'
        throw makeBridgeError({status: 'disconnected', error_code: 'invalid_response', error: 'Malformed Coordinator JSON response'})
      }
      const check = validateBridgePayload(obj, {stopOp, httpCode: Number(obj?.http_code || 0)})
      if (!check.valid) {
        if (!check.stale && check.status && myGen === sessionGen && (connStatus !== 'unpaired' || op === 'pair')) connStatus = check.status
        throw makeBridgeError(check)
      }
      if (op === 'unpair') { connStatus = 'unpaired'; stateEpoch += 1; stopEpoch += 1 }
      else if (op === 'pair') { connStatus = 'paired'; stateEpoch += 1; stopEpoch += 1 }
      else {
        if (!stopOp && (obj?.stop_latched === true || obj?.disposition === 'stopped')) { stopEpoch += 1; stateEpoch += 1 }
        else if (!stopOp && op !== 'getState') stateEpoch += 1
        if (connStatus !== 'unpaired') connStatus = 'paired'
      }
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
    let connStatus = 'local', stateEpoch = 0, stopEpoch = 0, stopInFlight = 0
    const req = async (path, method = 'GET', body, {op = 'mutation', stopOp = false} = {}) => {
      if (!stopOp && op !== 'pair' && op !== 'unpair' && stopInFlight > 0) {
        throw makeBridgeError({status: 'superseded', stale: true, error_code: 'stop_in_flight', error: 'Operation rejected while STOP is in flight'})
      }
      if (stopOp) { stopInFlight += 1; stopEpoch += 1; stateEpoch += 1 }
      const myEpoch = stateEpoch, myStopEpoch = stopEpoch
      const isSupersededByStop = () => !stopOp && op !== 'pair' && op !== 'unpair' && (myStopEpoch !== stopEpoch || stopInFlight > 0)
      const headers = {'X-HG-Token': meta.token}
      const init = {method, headers, cache: 'no-store'}
      if (body !== undefined) { headers['Content-Type'] = 'application/json'; init.body = JSON.stringify(body) }
      let res
      try { res = await fetch(meta.baseUrl + path, init) }
      catch (e) {
        if (stopOp) { stopInFlight = Math.max(0, stopInFlight - 1); stopEpoch += 1; stateEpoch += 1 }
        if (isSupersededByStop()) {
          throw makeBridgeError({status: 'superseded', stale: true, error_code: 'superseded_by_stop', error: 'Request superseded by STOP'})
        }
        if (op === 'getState' && myEpoch !== stateEpoch) {
          throw makeBridgeError({status: 'superseded', stale: true, error_code: 'stale_poll', error: 'Stale poll error'})
        }
        connStatus = 'disconnected'; throw makeBridgeError({status: 'disconnected', error_code: 'network_error', error: e.message || 'Disconnected from PC'})
      }
      let data = null, parseOk = true
      try { data = await res.json() } catch { parseOk = false }
      if (stopOp) { stopInFlight = Math.max(0, stopInFlight - 1); stopEpoch += 1; stateEpoch += 1 }
      if (isSupersededByStop()) {
        throw makeBridgeError({status: 'superseded', stale: true, error_code: 'superseded_by_stop', error: 'Request superseded by STOP'})
      }
      if (op === 'getState' && myEpoch !== stateEpoch) {
        throw makeBridgeError({status: 'superseded', stale: true, error_code: 'stale_poll', error: 'Poll superseded by STOP or newer state'})
      }
      if (!res.ok) {
        const mapped = statusFromHttp(res.status, data?.error_code)
        if (mapped) connStatus = mapped
        throw makeBridgeError({status: mapped, error_code: data?.error_code, http_code: res.status, detail: data?.detail || `HTTP ${res.status}`})
      }
      if (!parseOk) {
        connStatus = 'disconnected'
        throw makeBridgeError({status: 'disconnected', error_code: 'invalid_response', http_code: res.status, detail: 'Malformed Coordinator JSON response'})
      }
      const check = validateBridgePayload(data, {stopOp, httpCode: res.status})
      if (!check.valid) {
        if (check.status) connStatus = check.status
        throw makeBridgeError({...check, detail: check.error})
      }
      if (!stopOp && (data?.stop_latched === true || data?.disposition === 'stopped')) { stopEpoch += 1; stateEpoch += 1 }
      else if (!stopOp && op !== 'getState') stateEpoch += 1
      connStatus = 'local'
      return data
    }
    return {
      mode: 'http',
      getStatus: () => connStatus,
      getState: () => req('/api/v4/phone/state', 'GET', undefined, {op: 'getState'}),
      sendCommand: (text, idemp) => req('/api/v4/phone/command', 'POST', {text, idempotency_key: idemp}, {op: 'sendCommand', stopOp: STOP_TEXT_RE.test(String(text || ''))}),
      approve: (id, decision, rev) => req('/api/v4/phone/approve', 'POST', {task_id: id, decision, revision: rev}, {op: 'approve'}),
      resume: () => req('/api/v4/phone/resume', 'POST', {}, {op: 'resume'}),
      stop: () => req('/api/v4/phone/stop', 'POST', {}, {op: 'stop', stopOp: true}),
      pair: async () => req('/api/v4/phone/pair/start', 'POST', {device_name: 'Phone Browser'}, {op: 'pair'}),
      unpair: async () => ({ok: true, status: 'local'}),
    }
  }
  return createOfflineDemoTransport()
}
