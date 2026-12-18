// Trusted host reads one current snapshot. Never send names, file refs, settings or raw events to City.
import {DatabaseSync} from 'node:sqlite'
import {readFileSync,realpathSync} from 'node:fs'
import {createHash} from 'node:crypto'
import {join,resolve} from 'node:path'
import {fileURLToPath} from 'node:url'
import {isDeepStrictEqual} from 'node:util'

const home=fileURLToPath(new URL('../../../runtime/poseidon/',import.meta.url))
const states=new Map(Object.entries({QUEUED:'queued',RUNNING:'running',HELD:'paused',WITHDRAWN:'cancelled',ACCEPTED:'done',FAILED:'failed'}))
function check(ok){if(!ok) throw Error('Invalid Forge snapshot')}
export function snapshot(dir=home){
  const dbPath=join(dir,'hive.sqlite3')
  check(realpathSync.native(dbPath)===resolve(dbPath))
  const db=new DatabaseSync(dbPath,{readOnly:true})
  try{
    db.exec('PRAGMA trusted_schema=OFF; PRAGMA query_only=ON; BEGIN')
    const get=key=>JSON.parse(db.prepare('SELECT value FROM kv WHERE key=?').get(key)?.value??'null')
    const job=get('poseidon/latest')
    if(!job)return null
    check(typeof job==='string' && /^[a-f0-9]{32}$/.test(job))
    const key='forge/'+job
    const {event_cursor:seq,...row}=get(key)
    const events=db.prepare('SELECT seq,detail FROM events WHERE job_id=? ORDER BY seq').all(job)
    let previous=null
    for(const entry of events){
      const link=JSON.parse(entry.detail)
      check(link.schema==='hive-event-v1' && link.key===key && link.before_ref===previous &&
            typeof link.after_ref==='string' && /^artifacts\/[a-f0-9]{64}\.json$/.test(link.after_ref))
      previous=link.after_ref
    }
    const head=events.at(-1)
    const env=JSON.parse(head.detail)
    check(head.seq===seq && env.key===key && env.schema==='hive-event-v1')
    const ref=env.after_ref
    check(typeof ref==='string' && /^artifacts\/[a-f0-9]{64}\.json$/.test(ref))
    const path=join(dir,ref)
    check(realpathSync.native(path)===resolve(path))
    const bytes=readFileSync(path)
    check(createHash('sha256').update(bytes).digest('hex')===ref.slice(10,-5))
    check(isDeepStrictEqual(JSON.parse(bytes),row) && row.job===job && row.seat==='Poseidon' && row.model===null)
    const state=states.get(row.state)
    check(Array.isArray(row.inputs) && row.inputs.length>0 && row.inputs.length<=128 &&
          Array.isArray(row.results) && row.results.every(r=>typeof r.ok==='boolean'))
    if(state==='done'||state==='failed')check(row.cursor===row.inputs.length && (state==='done')===row.results.every(r=>r.ok))
    check(state && row.cursor===row.results.length && row.cursor<=row.inputs.length)
    return {source:'forge',run:job,task:'HIVE-242',attempt:row.generation,seq,state,truth:'live',
      kind:state==='running'?'render':'verify',progress:{done:row.cursor,total:row.inputs.length}}
  }finally{db.close()}
}

export async function connect(page,dir=home){
  let previous=0, prior, offline=false
  return async()=>{
    try {
      const event=snapshot(dir)
      if (!event && !previous) {
        if(offline)await page.evaluate(async()=>(await window.cardReady).restoreForge())
        offline=false
        return false
      }
      if (!event || event.seq<previous || event.seq===previous && !isDeepStrictEqual(event,prior))
        throw Error('Missing or inconsistent checkpoint')
      if(event.seq===previous && !offline)return false
      const ok=await page.evaluate(async ({event,restore})=>{
        const view=await window.cardReady
        if(!restore && !view.forgeSnapshot(event))return false
        if(restore) view.restoreForge()
        return true
      },{event,restore:offline && event.seq===previous})
      if(!ok)throw Error('Invalid live checkpoint')
      previous=event.seq
      prior=event
      offline=false
      return true
    }catch(error){
      if(!offline && !page.isClosed())await page.evaluate(async()=>(await window.cardReady).disconnectForge())
      offline=true
      throw error
    }
  }
}

const VALID_STATES=new Set(['queued','running','paused','cancelled','done','failed'])
export async function snapshotFromCoordinator(baseUrl,token,fetchImpl=globalThis.fetch){
  const url=String(baseUrl||'').replace(/\/$/,'')+'/api/forge/snapshot'
  const res=await fetchImpl(url,{headers:{'X-HG-Token':String(token||'')},cache:'no-store'})
  if(!res.ok)throw Error('Coordinator forge snapshot HTTP '+res.status)
  const payload=await res.json()
  const snap=payload?.snapshot??null
  if(snap===null)return null
  check(snap&&snap.source==='forge'&&snap.task==='HIVE-242'&&snap.truth==='live')
  check(typeof snap.run==='string'&&/^[a-f0-9]{32}$/.test(snap.run))
  check(Number.isInteger(snap.seq)&&snap.seq>=1)
  check(VALID_STATES.has(snap.state))
  check(snap.progress&&Number.isInteger(snap.progress.done)&&Number.isInteger(snap.progress.total)&&snap.progress.done>=0&&snap.progress.done<=snap.progress.total)
  return snap
}

export async function connectCoordinator(page,baseUrl,token,{fetchImpl=globalThis.fetch}={}){
  let previous=0,prior,offline=false
  return async()=>{
    try{
      const event=await snapshotFromCoordinator(baseUrl,token,fetchImpl)
      if(!event&&!previous){
        if(offline)await page.evaluate(async()=>(await window.cardReady).restoreForge())
        offline=false
        return false
      }
      if(!event||event.seq<previous||event.seq===previous&&!isDeepStrictEqual(event,prior))
        throw Error('Missing or inconsistent checkpoint')
      if(event.seq===previous&&!offline)return false
      const ok=await page.evaluate(async({event,restore})=>{
        const view=await window.cardReady
        if(!restore&&!view.forgeSnapshot(event))return false
        if(restore)view.restoreForge()
        return true
      },{event,restore:offline&&event.seq===previous})
      if(!ok)throw Error('Invalid live checkpoint')
      previous=event.seq
      prior=event
      offline=false
      return true
    }catch(error){
      if(!offline&&!page.isClosed())await page.evaluate(async()=>(await window.cardReady).disconnectForge())
      offline=true
      throw error
    }
  }
}
