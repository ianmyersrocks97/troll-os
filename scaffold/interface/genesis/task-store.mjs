// Stage 1B, slot M06 storage. Task records, tools and photo bytes stay on
// this device: IndexedDB database "hexgenie-tasks" in this browser profile,
// for this page's origin. No network. If IndexedDB is unavailable the same
// interface keeps everything in memory for this session only, and says so.
//
// Stores: tasks (records), tools (saved tools), blobs (photo bytes:
// orig/<task>/<file>, out/<task>/<item>, cover/<tool>).
// update() is the one atomic step: read a value (and any `with` values),
// change it, and write it with any blobs in the same transaction, or write
// nothing. extra may be a list, or a function of the value being written and
// the stored one, so what else is written or deleted is decided from what is
// stored inside the transaction, never from a tab's copy. Returning DELETE
// deletes the key. purge() decides inside one transaction everything a task
// holds (its originals, its results, the covers of tools made from it, and
// the copies and results of batches run on its photo) and removes it, keeping
// or deleting the record; strip(r) rewrites each such batch's record. clear() counts and empties
// every store in one transaction. A write that fails (a full disk, a value
// that cannot be stored) rejects; nothing of it is applied.
export const STORES=['tasks','tools','blobs']
export const DELETE=Symbol('delete')
const extras=(extra,next,cur)=>typeof extra==='function'?extra(next,cur):extra
const coverFrom=(tools,id)=>tools.filter(t=>t&&t.cover===true&&t.coverFrom===id)
// One purge, worked out from what is stored: the writes, and what they remove.
function planPurge(id,cur,orig,out,tools,derived,keep,strip){
  const covers=coverFrom(tools,id),kept=cur!==undefined&&keep?keep(cur):null
  const writes=[...(cur===undefined?[]:[kept?{s:'tasks',k:id,v:kept}:{s:'tasks',k:id,del:true}]),
    ...[...orig,...out].map(k=>({s:'blobs',k,del:true})),
    ...covers.flatMap(t=>[{s:'tools',k:t.id,v:{...t,cover:false,coverFrom:null}},{s:'blobs',k:'cover/'+t.id,del:true}])]
  const runs=[]
  // A batch's bytes go only with its record rewritten to say so (strip), never one without the other.
  if(strip)for(const [r,keys] of derived){
    if(!keys.length&&!r.inputs?.files?.some(f=>f.stored))continue
    runs.push({id:r.id,keys})
    writes.push(...keys.map(k=>({s:'blobs',k,del:true})),{s:'tasks',k:r.id,v:strip(r)})
  }
  return {writes,result:{found:cur!==undefined,kept,orig,out,covers,runs}}
}

export function memoryStore(){
  const data=new Map(STORES.map(s=>[s,new Map()]))
  const of=s=>{if(!data.has(s))throw Error('Unknown store');return data.get(s)}
  const copy=v=>v===undefined?undefined:structuredClone(v)
  const apply=list=>{const plan=list.map(w=>[of(w.s),w,w.del?null:structuredClone(w.v)]);for(const [m,w,v] of plan)w.del?m.delete(w.k):m.set(w.k,v)}
  return {
    kind:'memory',
    async get(s,k){return copy(of(s).get(k))},
    async put(s,k,v){of(s).set(k,structuredClone(v))},
    async del(s,k){of(s).delete(k)},
    async keys(s,prefix=''){return [...of(s).keys()].filter(k=>k.startsWith(prefix))},
    async all(s){return [...of(s).values()].map(v=>structuredClone(v))},
    async update(s,k,fn,extra=[],{with:also=[]}={}){
      const cur=copy(of(s).get(k)),next=fn(cur,...also.map(([a,b])=>copy(of(a).get(b))))
      if(next===undefined)return undefined
      // Work out every write before applying any, as a transaction would.
      const list=[next===DELETE?{s,k,del:true}:{s,k,v:next},...extras(extra,next,cur)]
      apply(list)
      return next
    },
    async writeAll(list){apply(list)},
    async purge(id,{keep=null,strip=null}={}){
      const cur=copy(of('tasks').get(id)),pre=k=>[...of('blobs').keys()].filter(x=>x.startsWith(k))
      const derived=[...of('tasks').values()].filter(r=>r?.run?.from===id&&r.id!==id).map(copy)
      const plan=planPurge(id,cur,pre('orig/'+id+'/'),pre('out/'+id+'/'),[...of('tools').values()].map(copy),
        derived.map(r=>[r,[...pre('orig/'+r.id+'/'),...pre('out/'+r.id+'/')]]),keep,strip)
      apply(plan.writes)
      return plan.result
    },
    async clear(){const n={tasks:of('tasks').size,tools:of('tools').size};for(const m of data.values())m.clear();return n}
  }
}

const done=r=>new Promise((res,rej)=>{r.onsuccess=()=>res(r.result);r.onerror=()=>rej(r.error)})
const finished=t=>new Promise((res,rej)=>{t.oncomplete=()=>res();t.onabort=t.onerror=()=>rej(t.error||Error('Storage write failed'))})
export async function openStore(name='hexgenie-tasks',idb=globalThis.indexedDB){
  if(!idb)throw Error('No IndexedDB')
  const req=idb.open(name,1)
  req.onupgradeneeded=()=>{for(const s of STORES)if(!req.result.objectStoreNames.contains(s))req.result.createObjectStore(s)}
  const db=await done(req)
  // Another tab upgrading the database: let go rather than block it.
  db.onversionchange=()=>db.close()
  const tx=(names,mode='readonly')=>db.transaction(names,mode)
  return {
    kind:'indexeddb',
    async get(s,k){return done(tx(s).objectStore(s).get(k))},
    async put(s,k,v){const t=tx(s,'readwrite');try{t.objectStore(s).put(v,k)}catch(e){try{t.abort()}catch{};throw e}return finished(t)},
    async del(s,k){const t=tx(s,'readwrite');t.objectStore(s).delete(k);return finished(t)},
    async keys(s,prefix=''){
      const range=prefix?IDBKeyRange.bound(prefix,prefix+'\uffff'):undefined
      return done(tx(s).objectStore(s).getAllKeys(range))
    },
    async all(s){return done(tx(s).objectStore(s).getAll())},
    update(s,k,fn,extra=[],{with:also=[]}={}){
      return new Promise((res,rej)=>{
        const t=tx(STORES,'readwrite')
        let next
        t.oncomplete=()=>res(next)
        t.onabort=t.onerror=()=>rej(t.error||Error('Storage write failed'))
        const reads=[[s,k],...also].map(([a,b])=>t.objectStore(a).get(b))
        let left=reads.length
        const go=()=>{
          try{
            next=fn(...reads.map(r=>r.result))
            if(next===undefined)return
            next===DELETE?t.objectStore(s).delete(k):t.objectStore(s).put(next,k)
            for(const w of extras(extra,next,reads[0].result))w.del?t.objectStore(w.s).delete(w.k):t.objectStore(w.s).put(w.v,w.k)
          }catch(e){try{t.abort()}catch{};return rej(e)}
        }
        for(const r of reads)r.onsuccess=()=>{if(!--left)go()}
      })
    },
    writeAll(list){
      return new Promise((res,rej)=>{
        if(!list.length)return res()
        const t=tx([...new Set(list.map(w=>w.s))],'readwrite')
        t.oncomplete=()=>res()
        t.onabort=t.onerror=()=>rej(t.error||Error('Storage write failed'))
        try{for(const w of list)w.del?t.objectStore(w.s).delete(w.k):t.objectStore(w.s).put(w.v,w.k)}
        catch(e){try{t.abort()}catch{};rej(e)}
      })
    },
    purge(id,{keep=null,strip=null}={}){
      return new Promise((res,rej)=>{
        const t=tx(STORES,'readwrite'),tasks=t.objectStore('tasks'),tools=t.objectStore('tools'),blobs=t.objectStore('blobs')
        let result
        t.oncomplete=()=>res(result)
        t.onabort=t.onerror=()=>rej(t.error||Error('Storage write failed'))
        const range=p=>IDBKeyRange.bound(p,p+'\uffff')
        const fail=e=>{try{t.abort()}catch{};rej(e)}
        const reads={cur:tasks.get(id),all:tasks.getAll(),orig:blobs.getAllKeys(range('orig/'+id+'/')),out:blobs.getAllKeys(range('out/'+id+'/')),tools:tools.getAll()}
        let left=5
        // Second step, still in the same transaction: the stored keys of each batch run on this photo.
        const go=()=>{
          try{
            const derived=reads.all.result.filter(r=>r?.run?.from===id&&r.id!==id)
            const keys=derived.map(()=>[])
            let more=derived.length*2
            const finish=()=>{
              try{
                const plan=planPurge(id,reads.cur.result,reads.orig.result,reads.out.result,reads.tools.result,derived.map((r,i)=>[r,keys[i]]),keep,strip)
                for(const w of plan.writes)w.del?t.objectStore(w.s).delete(w.k):t.objectStore(w.s).put(w.v,w.k)
                result=plan.result
              }catch(e){fail(e)}
            }
            if(!more)return finish()
            derived.forEach((r,i)=>{for(const p of ['orig/','out/'])blobs.getAllKeys(range(p+r.id+'/')).onsuccess=e=>{keys[i].push(...e.target.result);if(!--more)finish()}})
          }catch(e){fail(e)}
        }
        for(const r of Object.values(reads))r.onsuccess=()=>{if(!--left)go()}
      })
    },
    clear(){
      return new Promise((res,rej)=>{
        const t=tx(STORES,'readwrite'),n={}
        t.oncomplete=()=>res(n)
        t.onabort=t.onerror=()=>rej(t.error||Error('Storage write failed'))
        let left=2
        for(const s of ['tasks','tools'])t.objectStore(s).count().onsuccess=e=>{n[s]=e.target.result;if(!--left)for(const x of STORES)t.objectStore(x).clear()}
      })
    }
  }
}
