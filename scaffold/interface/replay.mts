import { readFileSync } from 'node:fs'

type State = 'queued'|'running'|'blocked'|'paused'|'failed'|'done'|'cancelled'
type Role = 'craft'|'image'|'model3d'|'plan'|'device'|'sound'
type Truth = 'planned'|'illustrative'|'simulated'|'live'|'verified'
type Kind = 'order'|'survey'|'assemble'|'trial'|'encounter'|'repair'|'unlock'|
  'wait'|'download'|'load'|'generate'|'render'|'verify'|'retry'|
  'hold'|'pauseAck'|'resume'|'stop'|'speak'|'listen'|'handoff'
export interface HiveEvent {
  source:string; eventId:string; seq:number; ts:number; run:string; task:string
  attempt:number; role:Role; kind:Kind; truth:Truth; state?:State
  revision?:string; evidence?:string; parent?:string; device?:string
  progress?:{done?:number; total?:number; unit?:string}
  checks?:{passed:number; total:number; failed?:string}
  blocker?:string; urgency?:0|1|2; artifact?:string; actions?:string[]
}
type Task = HiveEvent & {state:State}
export type Snapshot = {
  seq:number; ts:number; tasks:Task[]
  level:{shown:'butler'|'genie'|'pantheon'; selected?:Role; active:Role[]; expandedCrew:boolean}
}
const key = (e:HiveEvent) => JSON.stringify([e.source,e.run,e.task,e.attempt])
const identity = (e:HiveEvent) => JSON.stringify([e.source,e.run,e.eventId])
function count(n:number) {
  if (!Number.isSafeInteger(n) || n < 0) throw Error('Invalid counter')
  return n
}

// One ordered stream. A missing delta freezes projection until a covering snapshot arrives.
export class Projection {
  #tasks = new Map<string,Task>()
  #seen = new Set<string>()
  #snapshot:Snapshot
  #gap = 0
  #request:(seq:number)=>void

  constructor(snapshot:Snapshot, request:(seq:number)=>void) {
    this.#request = request
    this.#snapshot = structuredClone(snapshot)
    this.restore(snapshot)
  }

  restore(snapshot:Snapshot) {
    if (count(snapshot.seq) < Math.max(this.#gap,this.#snapshot.seq)) throw Error('Stale snapshot')
    count(snapshot.ts)
    const copy = structuredClone(snapshot)
    const tasks = new Map<string,Task>()
    for (const task of copy.tasks) {
      count(task.ts)
      count(task.attempt)
      if (!task.state || count(task.seq)>copy.seq || tasks.has(key(task))) throw Error('Invalid task snapshot')
      tasks.set(key(task),task)
    }
    this.#tasks = tasks
    this.#seen = new Set(copy.tasks.map(identity))
    this.#snapshot = copy
    this.#gap = 0
  }

  apply(event:HiveEvent) {
    const e = structuredClone(event)
    if (count(e.seq)<=this.#snapshot.seq) return 'duplicate'
    if (this.#gap || e.seq!==this.#snapshot.seq+1) {
      const first = !this.#gap
      this.#gap = Math.max(this.#gap,e.seq)
      if (first) this.#request(this.#snapshot.seq+1)
      return 'gap'
    }
    if (count(e.ts)<this.#snapshot.ts) throw Error('Timestamp regression')
    if (this.#seen.has(identity(e))) {
      this.#snapshot.seq = e.seq
      this.#snapshot.ts = e.ts
      return 'duplicate'
    }
    count(e.attempt)
    const old = this.#tasks.get(key(e))
    const state = e.state ?? old?.state
    if (!state) throw Error('Initial state required')
    const next:Task = {...old,...e,state}
    if (old?.progress && e.progress) next.progress = {...old.progress,...e.progress}
    if (state!=='blocked' && state!=='failed') delete next.blocker
    this.#tasks.set(key(e),next)
    this.#seen.add(identity(e))
    this.#snapshot.seq = e.seq
    this.#snapshot.ts = e.ts
    return 'applied'
  }

  read(now:number) {
    const age = count(now)-this.#snapshot.ts
    return structuredClone({...this.#snapshot,tasks:[...this.#tasks.values()],
      ageMs:age<0 ? null : age, pendingSnapshot:!!this.#gap})
  }
}

// Explicit allowlist. HIVE queue rows are a point-in-time snapshot, never a native event history.
type Queue = {version:number; updated:string; execution:string; tasks:{
  id:string; attempt:number; updated:string; state:string; blocker?:string|null
}[]}
export function fromQueue(queue:Queue, session:string, truth:Truth):Snapshot {
  if (queue.version!==1) throw Error('Unknown queue format')
  const states = new Map<string,State>([['DONE','done'],['BLOCKED_HARD','blocked'],['BLOCKED_OWNER','blocked']])
  const tasks = queue.tasks.map((row):Task=>{
    const state = states.get(row.state)
    if (!state || !row.id) throw Error('Unsupported queue row')
    return {source:'overseer',run:session,task:row.id,attempt:count(row.attempt),
      seq:0,eventId:JSON.stringify([row.id,row.attempt]),ts:count(Date.parse(row.updated)),
      role:'plan',kind:'order',truth,state,
      ...(state==='blocked' ? {blocker:row.blocker || 'unknown'} : {})}
  })
  return {seq:0,ts:count(Date.parse(queue.updated)),tasks,
    level:{shown:'butler',active:[],expandedCrew:false}}
}

// Trusted local fixture JSON only. Virtual time makes captures reproducible without sleeping.
export function replay(file:URL, now:number) {
  const {queue,session,events}: {queue:Queue;session:string;events:HiveEvent[]} =
    JSON.parse(readFileSync(file,'utf8'))
  const requests:number[] = []
  const projection = new Projection(fromQueue(queue,session,'simulated'),seq=>requests.push(seq))
  const start = Date.parse(queue.updated)
  if (now<start) throw Error("Clock precedes snapshot")
  const frames = [projection.read(start)]
  let previous = start
  for (const event of events) {
    if (event.run!==session || event.truth!=='simulated') throw Error('Fixture provenance mismatch')
    if (count(event.ts)<previous) throw Error('Unordered fixture')
    previous = event.ts
    if (event.ts>now) continue
    if (projection.apply(event)==='applied') frames.push(projection.read(event.ts))
  }
  const final = projection.read(now)
  const caption = ['REPLAY',session,'simulated',new Date(final.ts).toISOString(),
    final.ageMs===null?'age unknown':final.ageMs+' ms old',
    ...(final.pendingSnapshot?['snapshot pending']:[]),'effects off'].join(' | ')
  return {caption,requests,frames,final}
}
