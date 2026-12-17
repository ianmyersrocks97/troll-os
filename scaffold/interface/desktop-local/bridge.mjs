// Only the fixed local samples cross this boundary. The desk never supplies
// an executable, profile, path, arguments, environment or arbitrary text.
import {spawn} from 'node:child_process'
import {createHash} from 'node:crypto'
import {readFileSync, lstatSync, realpathSync} from 'node:fs'
import {dirname, resolve} from 'node:path'
import {fileURLToPath} from 'node:url'

export const root = resolve(dirname(fileURLToPath(import.meta.url)), '../../..')
export const checks = resolve(root, '../genesis-checks-1217')
const python = 'D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe'
const worker = 'ops/typed_bridge/worker.py'
const profile = resolve(checks, 'typed-genie/trial-bd9e1217')
const ids = ['C1','C2','C3']
const keys = Object.freeze({
  compare:['pair'], checklist:['job','selected'], open:['job'],
  cite:['job','change','side'], status:[], restart:[]
})
const schema = 'typed-bridge-v1'

export function requireSafe(test) {
  if (!test) throw new Error('Notes operation refused')
}

export function checkedBytes(path, hash, limit = 2 ** 20) {
  const file = resolve(path)
  const st = lstatSync(file)
  requireSafe(st.isFile() && st.nlink === 1 && st.size <= limit && realpathSync.native(file) === file)
  const bytes = readFileSync(file)
  requireSafe(bytes.length === st.size && createHash('sha256').update(bytes).digest('hex') === hash)
  return bytes
}

export function launcherPins() {
  requireSafe(process.platform === 'win32' && root === resolve('D:/hive-work/genesis-1217'))
  checkedBytes(python,'21bb438c0d4a6f1f164b9a646f6ee000340185e5871180aec06db8d3f07c0082')
  checkedBytes(resolve(root,worker),'8b1f0c60fd4f2007d5cc0e96093b255f33c969e98bcde78654945fbb3f2c9c48')
  checkedBytes(resolve(root,'ops/typed_bridge/contract.py'),'d1ec27a52aa9b3693aa487b6edc3743616ac7602239d6119dfe92e978ef0e7fd')
}

export function environment() {
  const local = Object.fromEntries(['TMP','TEMP','HOME','USERPROFILE','APPDATA','LOCALAPPDATA',
    'XDG_CACHE_HOME','XDG_CONFIG_HOME','XDG_DATA_HOME','HIVE_STATE_DIR'].map(k=>[k,profile]))
  return {...local, SYSTEMROOT:'C:\\Windows', WINDIR:'C:\\Windows', SYSTEMDRIVE:'C:',
    PATH:dirname(python)+';C:\\Windows\\System32', HIVE_RESOURCE_FIXTURE:'1',
    DO_NOT_TRACK:'1', OTEL_SDK_DISABLED:'true', DBOS_DISABLE_TELEMETRY:'true'}
}

function value(obj,key) {
  const d = Object.getOwnPropertyDescriptor(obj,key)
  requireSafe(d?.enumerable && Object.hasOwn(d,'value'))
  return d.value
}

export function request(input) {
  requireSafe(input && typeof input === 'object' && Object.getPrototypeOf(input) === Object.prototype)
  const action = value(input,'action')
  requireSafe(typeof action === 'string' && Object.hasOwn(keys,action) && value(input,'schema') === schema)
  requireSafe(Reflect.ownKeys(input).length === 2 + keys[action].length)
  const packet = {schema,action}
  for (const k of keys[action]) {
    const v = value(input,k)
    if (k === 'selected') {
      requireSafe(Array.isArray(v) && Object.getPrototypeOf(v) === Array.prototype &&
        v.length === 2 && Reflect.ownKeys(v).length === 3)
      const a = value(v,0), b = value(v,1)
      requireSafe(ids.includes(a) && ids.includes(b) && a < b)
      packet[k] = Object.freeze([a,b])
    } else {
      requireSafe(typeof v === 'string')
      if (k === 'job') requireSafe(v.length === 19 && /^wo-[0-9a-f]{16}$/.test(v))
      if (k === 'pair') requireSafe(v === 'harbor' || v === 'orchard')
      if (k === 'change') requireSafe(ids.includes(v))
      if (k === 'side') requireSafe(v === 'before' || v === 'after')
      packet[k] = v
    }
  }
  requireSafe(Buffer.byteLength(JSON.stringify(packet)) <= 512)
  return Object.freeze(packet)
}

function sorted(x, depth = 0) {
  requireSafe(depth <= 7)
  if (Array.isArray(x)) return x.map(v => sorted(v,depth+1))
  if (!x || typeof x !== 'object') return x
  return Object.fromEntries(Object.keys(x).sort().map(k => [k,sorted(x[k],depth+1)]))
}

export function decode(buffer,code) {
  requireSafe(Buffer.isBuffer(buffer) && buffer.length > 0 && buffer.length <= 24576 &&
    (code === 0 || code === 2) && buffer.at(-1) === 10)
  const line = buffer.toString('latin1')
  requireSafe(!/[^\x20-\x7e]/.test(line.slice(0,-1)))
  const reply = JSON.parse(line)
  requireSafe(reply?.ok === (code === 0) && JSON.stringify(sorted(reply))+'\n' === line)
  return reply
}

// Control belongs to the launcher. A page cannot select a timer or process.
// The worker additionally imposes a 180 second wall on the actual interpreter.
export function collect(child,bytes,deadline = 190000) {
  return new Promise((accept,reject) => {
    let size = 0, failed = false, done = false
    const chunks = []
    function refuse() {
      if (done) return
      failed = done = true
      clearTimeout(timer)
      if (child.exitCode === null && !child.killed) child.kill()
      reject(new Error('Sample could not be checked'))
    }
    const timer = setTimeout(refuse,deadline)
    child.on('error',refuse)
    for (const pipe of child.stdio) pipe.on('error',refuse)
    child.stderr.on('data',refuse)
    child.stdout.on('data',chunk => {
      if ((size += chunk.length) > 24576) return refuse()
      if (!failed) chunks.push(chunk)
    })
    child.once('close',(code,signal)=>{
      if (done) return
      if (signal) return refuse()
      try {
        const reply = decode(Buffer.concat(chunks),code)
        clearTimeout(timer)
        done = true
        accept(reply)
      } catch { refuse() }
    })
    child.stdin.end(bytes)
  })
}

export function pipe(input) {
  const bytes = Buffer.from(JSON.stringify(request(input)))
  launcherPins()
  const child = spawn(python,['-IB',worker],{
    cwd:root, shell:false, windowsHide:true, stdio:['pipe','pipe','pipe'], env:environment()
  })
  return collect(child,bytes)
}

async function verifier() {
  checkedBytes(resolve(root,'scaffold/interface/genesis/notes-live.mjs'),
    '53c4af5761bf5fbdbd15579584a751d93ed48b59b66e35e0f7aa6a7a99041a20')
  checkedBytes(resolve(root,'scaffold/interface/genesis/controls.mjs'),
    'f54a89f9c365c1a5db753b164a8fc073a4de1f90d6bd8570238d6c9b9ee5d552')
  return (await import('../genesis/notes-live.mjs')).checkNotesReply
}

// Each desk window has its own history. Status and restart invalidate full
// reports. Reopen must then verify both generations before citations or edits.
export async function session(transport = pipe) {
  const verify = await verifier()
  let history = new Map(), busy = false
  return async input => {
    const packet = request(input)
    requireSafe(!busy)
    busy = true
    try {
      const card = history.get(packet.job)
      if (packet.job) requireSafe(card?.verified === true && card.state === 'ACCEPTED')
      const parent = card?.recipe === 'checklist' ?
        [...history.values()].find(v=>v.recipe === 'compare' && v.pair === card.pair && v.verified) : undefined
      if (packet.action === 'checklist') requireSafe(card.recipe === 'compare' && card.changes)
      if (packet.action === 'cite') requireSafe(card.changes?.some(c=>c.id === packet.change && c[packet.side]))
      if (card?.recipe === 'checklist') requireSafe(parent)
      const reply = await verify(packet,await transport(packet),card,parent)
      if (reply.ok) {
        const data = reply.result
        if (['status','restart'].includes(packet.action)) history = new Map(data.jobs.map(v=>[v.job,v]))
        else if (packet.action !== 'cite') {
          const old = history.get(data.job)
          if (old) requireSafe(old.pair === data.pair && old.recipe === data.recipe &&
            old.selected.join() === data.selected.join() && (!old.receipt_sha256 ||
            (old.receipt_sha256 === data.receipt_sha256 && old.markdown_sha256 === data.markdown_sha256)))
          requireSafe(old || history.size < 8)
          history.set(data.job,data)
        }
      }
      return reply
    } finally { busy = false }
  }
}
